#!/usr/bin/env python3
"""MT-Lab OT Daily Brief collector, enricher, and archive builder.

Standard-library Python 3 only (zero third-party dependencies).
Fetches 24 live-verified OT/ICS cybersecurity feeds, scores and filters
for operational technology relevance, enriches with CVEs, vendors, protocols,
Purdue layers, critical infrastructure sectors, and MITRE ATT&CK for ICS
tactics, deduplicates stories, and writes static JSON/JS/Markdown outputs.
"""

from __future__ import annotations

import concurrent.futures
import email.utils
import hashlib
import html
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except Exception:  # pragma: no cover
    ZoneInfo = None  # type: ignore[assignment]
    ZoneInfoNotFoundError = Exception  # type: ignore[assignment]


ROOT_DIR = Path(__file__).resolve().parent.parent
SOURCES_PATH = ROOT_DIR / "sources.json"
DATA_DIR = ROOT_DIR / "data"
ARCHIVE_DIR = DATA_DIR / "archive"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
REQUEST_TIMEOUT = 14
MAX_WORKERS = 10
MAX_ITEMS_PER_RSS = 25
MAX_STORIES_IN_BRIEF = 90
SSL_CTX = ssl.create_default_context()


# ---------------------------------------------------------------------------
# Timezone Helpers (US Central Time without requiring tzdata on Windows)
# ---------------------------------------------------------------------------

def _nth_sunday(year: int, month: int, n: int) -> int:
    first = datetime(year, month, 1)
    # weekday(): Monday=0 ... Sunday=6
    offset = (6 - first.weekday()) % 7
    return 1 + offset + 7 * (n - 1)


def _central_tz_for_utc(dt_utc: datetime) -> timezone:
    """Fallback US Central DST rule (2nd Sun Mar 08:00 UTC -> 1st Sun Nov 07:00 UTC)."""
    year = dt_utc.year
    dst_start = datetime(year, 3, _nth_sunday(year, 3, 2), 8, 0, tzinfo=timezone.utc)
    dst_end = datetime(year, 11, _nth_sunday(year, 11, 1), 7, 0, tzinfo=timezone.utc)
    if dst_start <= dt_utc < dst_end:
        return timezone(timedelta(hours=-5), name="CDT")
    return timezone(timedelta(hours=-6), name="CST")


def to_central(dt: datetime) -> tuple[datetime, str]:
    dt_utc = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    if ZoneInfo is not None:
        try:
            z = ZoneInfo("America/Chicago")
            local = dt_utc.astimezone(z)
            return local, local.tzname() or "CT"
        except ZoneInfoNotFoundError:
            pass
    tz = _central_tz_for_utc(dt_utc)
    local = dt_utc.astimezone(tz)
    return local, tz.tzname(local) or "CT"


def format_ct(dt: datetime) -> str:
    local, abbr = to_central(dt)
    hour = local.strftime("%I").lstrip("0") or "12"
    return f"{local.strftime('%b')} {local.day}, {local.year} {hour}:{local.strftime('%M')} {abbr}"


def format_ct_short(dt: datetime) -> str:
    local, abbr = to_central(dt)
    hour = local.strftime("%I").lstrip("0") or "12"
    return f"{local.strftime('%b')} {local.day}, {hour}:{local.strftime('%M')} {abbr}"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_date(raw: str | None) -> datetime:
    if not raw:
        return now_utc()
    text = raw.strip()
    # RFC 2822
    try:
        parsed = email.utils.parsedate_to_datetime(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except Exception:
        pass
    # ISO 8601
    iso = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except Exception:
        pass
    # YYYY-MM-DD
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 12, 0, tzinfo=timezone.utc)
    return now_utc()


# ---------------------------------------------------------------------------
# HTTP & Text Helpers
# ---------------------------------------------------------------------------

def http_get(url: str, extra_headers: dict[str, str] | None = None, timeout: int = REQUEST_TIMEOUT) -> bytes:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, application/json, text/xml;q=0.9, */*;q=0.8",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        return resp.read()


def clean_text(raw: str | None, max_len: int = 420) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<script[^>]*>.*?</script>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<style[^>]*>.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    # Replace em-dashes and spaced en-dashes with clean punctuation for UI hygiene
    text = text.replace("\u2014", ", ").replace(" \u2013 ", ", ").replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        cut = text[: max_len - 3].rsplit(" ", 1)[0]
        return (cut or text[: max_len - 3]).rstrip(".,;:") + "..."
    return text


def local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def strip_source_suffix(title: str) -> str:
    # Google News titles append " - Publisher Name"
    return re.sub(r"\s+-\s+[^-]{2,45}$", "", title).strip()


# ---------------------------------------------------------------------------
# OT/ICS Domain Dictionaries
# ---------------------------------------------------------------------------

OT_STRONG_TERMS = [
    r"\bot\b", r"\bics\b", r"\bscada\b", r"\bplc\b", r"\bplcs\b", r"\brtu\b", r"\bdcs\b",
    r"\bhmi\b", r"\bbms\b", r"\bbas\b", r"\biiot\b", r"\bcps\b", r"\bcyber[- ]physical\b",
    r"\boperational technology\b", r"\bindustrial control\b", r"\bindustrial automation\b",
    r"\bcritical infrastructure\b", r"\bpurdue\b", r"\biec\s*62443\b", r"\bisa\s*62443\b",
    r"\b62443\b", r"\b800-82\b", r"\bnerc\s*cip\b", r"\bsis\b", r"\bsafety instrumented\b",
    r"\bmodbus\b", r"\bdnp3\b", r"\bopc\s*ua\b", r"\bprofinet\b", r"\bs7comm\b", r"\bbacnet\b",
    r"\bethernet/ip\b", r"\bsubstation\b", r"\bpower grid\b", r"\belectric grid\b",
    r"\bwater utility\b", r"\bwastewater\b", r"\bwater treatment\b", r"\bpipeline\b",
    r"\brefinery\b", r"\bchemical plant\b", r"\bcold[- ]chain\b", r"\bfirmware\b",
    r"\bindustrial\b", r"\bmanufacturing\b", r"\bfactory\b", r"\bsmart grid\b",
    r"\bvolt typhoon\b", r"\bsandworm\b", r"\bchernovite\b", r"\belectrum\b", r"\bfrostygoop\b",
    r"\bpipedream\b", r"\bindustroyer\b", r"\btriton\b", r"\bcoldriver\b", r"\bcyberav3ngers\b",
    r"\bicsa-\d{2}-\d{3}-\d{2}\b", r"\bicsma-\d{2}-\d{3}-\d{2}\b",
    r"\bsiemens\b", r"\bschneider electric\b", r"\brockwell\b", r"\ballen[- ]bradley\b",
    r"\bhoneywell\b", r"\babb\b", r"\bemerson\b", r"\byokogawa\b", r"\bmissubishi electric\b",
    r"\bomron\b", r"\bmoxa\b", r"\bwago\b", r"\bphoenix contact\b", r"\bhirschmann\b",
    r"\bbeckhoff\b", r"\bbelden\b", r"\bge vernova\b", r"\bge digital\b", r"\bjohnson controls\b",
    r"\btrane\b", r"\bunitronics\b", r"\bhitachi energy\b", r"\bschweitzer\b", r"\bsel\b",
    r"\bdragos\b", r"\bclaroty\b", r"\bnozomi\b", r"\btxone\b", r"\bwaterfall security\b",
    r"\barmis\b", r"\bforescout\b", r"\benergy sector\b", r"\butility\b", r"\butilities\b",
    r"\bgrid\b", r"\bnuclear\b", r"\blng\b", r"\baviation\b", r"\bmaritime\b", r"\brail\b",
    r"\bwarehouse\b", r"\bdistribution center\b", r"\bautomated material\b", r"\bfreight\b",
    r"\biot\b", r"\bedge device\b", r"\brouter\b", r"\bmedical device\b", r"\binfusion pump\b",
]
OT_STRONG_RE = re.compile("|".join(OT_STRONG_TERMS), re.I)

# Weak terms alone shouldn't drag in generic enterprise IT news (only used for Utility Dive / scoring)
OT_CYBER_RE = re.compile(
    r"\b(cyber|hack|hacked|hacking|hacker|malware|ransomware|vulnerabilit|exploit|breach|"
    r"attack|threat|cve-\d{4}|advisory|patch|zero-day|0-day|botnet|apt|espionage|security|"
    r"outage|resilience|compliance|cip|nist|cisa|ransom|intrusion|phishing|backdoor)\b",
    re.I,
)

# High-value core OT keywords (strong signal even without explicit "cyber" word for Tier 1)
CORE_ICS_RE = re.compile(
    r"\b(plc|scada|rtu|dcs|hmi|ics|operational technology|ot cybersecurity|icsa-|icsma-|"
    r"modbus|dnp3|profinet|s7comm|opc ua|bacnet|iec\s*62443|nerc\s*cip|800-82|purdue|"
    r"siemens|schneider|rockwell|honeywell|abb|emerson|yokogawa|moxa|wago|unitronics|"
    r"beckhoff|phoenix contact|ge vernova|hitachi energy|frostygoop|pipedream|sandworm|"
    r"volt typhoon|cyberav3ngers|dragos|claroty|nozomi|txone|water utility|wastewater|"
    r"substation|critical infrastructure|industrial control|safety instrumented)\b",
    re.I,
)

VENDORS = {
    "Siemens": r"\bsiemens\b|\bsimatic\b|\bsinema\b|\bscalance\b|\bwincc\b|\bspectrum power\b|\btia portal\b",
    "Schneider Electric": r"\bschneider electric\b|\bmodicon\b|\becostruxure\b|\btricorex\b|\btriconex\b|\bapc\b",
    "Rockwell Automation": r"\brockwell\b|\ballen[- ]bradley\b|\bcontrollogix\b|\bfactorytalk\b|\bcompactlogix\b|\bstratix\b",
    "Honeywell": r"\bhoneywell\b|\bexperion\b|\bfield device manager\b|\bforge\b|\bsafety manager\b",
    "ABB": r"\babb\b|\bability\b|\bsymphony\b|\b800xa\b|\baspect\b",
    "Emerson": r"\bemerson\b|\bdeltav\b|\bovation\b|\brosemount\b",
    "Yokogawa": r"\byokogawa\b|\bcentum\b|\bprosafe\b",
    "GE Vernova": r"\bge vernova\b|\bge digital\b|\bifix\b|\bproficy\b|\bcimplicity\b|\bmark vi",
    "Mitsubishi Electric": r"\bmitsubishi electric\b|\bmelsec\b|\bgx works\b",
    "Omron": r"\bomron\b|\bsysmac\b|\bnj\d\b|\bnx\d\b",
    "Moxa": r"\bmoxa\b|\bedr-\b|\bmggate\b|\bnport\b",
    "WAGO": r"\bwago\b|\bpfc200\b|\bpfc100\b",
    "Phoenix Contact": r"\bphoenix contact\b|\bplcnext\b|\bfl mguard\b",
    "Johnson Controls": r"\bjohnson controls\b|\bmetasys\b|\bfacility explorer\b",
    "Hitachi Energy": r"\bhitachi energy\b|\brelion\b|\bmicroscada\b",
    "Unitronics": r"\bunitronics\b|\bvision\s*plc\b|\bunistream\b",
    "Beckhoff": r"\bbeckhoff\b|\btwincat\b",
    "Advantech": r"\badvantech\b|\bwebaccess\b|\beci\b",
    "Baxter / Medical": r"\bbaxter\b|\bbd\s+pyxis\b|\bmedtronic\b|\bphilips\b|\bicsma-\b",
    "Cisco": r"\bcisco\b|\bcatalyst ie\b|\bfirepower\b|\basa\b|\bmeraki\b",
    "Fortinet": r"\bfortinet\b|\bfortigate\b|\bfortios\b|\bfortisiem\b",
    "Palo Alto": r"\bpalo alto\b|\bpan-os\b",
    "Ivanti": r"\bivanti\b",
    "Dragos": r"\bdragos\b",
    "Claroty": r"\bclaroty\b|\bteam82\b",
    "Nozomi Networks": r"\bnozomi\b",
}

PROTOCOLS = {
    "Modbus": r"\bmodbus\b",
    "EtherNet/IP (CIP)": r"\bethernet/ip\b|\bcip\b|\benip\b",
    "PROFINET": r"\bprofinet\b|\bprofibus\b",
    "S7comm": r"\bs7comm\b|\bs7-1200\b|\bs7-1500\b|\bs7-300\b|\bs7-400\b",
    "DNP3": r"\bdnp3\b",
    "OPC UA": r"\bopc[- ]?ua\b|\bopc[- ]?da\b",
    "IEC 61850": r"\biec\s*61850\b|\bgoose\b|\bmms\b",
    "IEC 104": r"\biec\s*104\b|\biec\s*60870\b",
    "HART / Fieldbus": r"\bhart\b|\bfieldbus\b|\bethercat\b",
    "BACnet": r"\bbacnet\b",
    "MQTT": r"\bmqtt\b|\bsparkplug\b",
    "RADIUS / Auth": r"\bradius\b|\bkerberos\b|\bsaml\b|\bldap\b",
    "SNMP": r"\bsnmp\b",
    "HTTP/HTTPS API": r"\brest api\b|\bweb interface\b|\bweb server\b|\bhttp\b|\biis\b",
    "SSH / Telnet / RDP": r"\bssh\b|\btelnet\b|\brdp\b|\bvnc\b",
}

SECTORS = {
    "Energy & Grid": r"\benergy\b|\bpower\b|\belectric\b|\bgrid\b|\bsubstation\b|\butilit(?:y|ies)\b|\bnerc\b|\bsolar\b|\bwind\b|\bnuclear\b|\bturbine\b",
    "Manufacturing": r"\bmanufactur|\bfactory\b|\bindustrial automation\b|\bautomotive\b|\bsemiconductor\b|\bplc\b|\brobotic|\bplant floor\b|\bdiscrete\b",
    "Water & Wastewater": r"\bwater\b|\bwastewater\b|\bmunicipal\b|\btreatment plant\b|\bunitronics\b|\bsewage\b|\bpump station\b",
    "Oil, Gas & Chemical": r"\boil\b|\bgas\b|\bpipeline\b|\brefiner|\bpetrochem|\bchemical\b|\blng\b|\bupstream\b|\bdownstream\b",
    "Logistics & Cold-Chain": r"\blogistics\b|\bsupply chain\b|\bwarehouse\b|\bdistribution center\b|\bcold[- ]chain\b|\bmaritime\b|\bport\b|\brail\b|\baviation\b|\bfreight\b|\btransportation\b",
    "Healthcare & Pharma": r"\bhealthcare\b|\bhospital\b|\bmedical\b|\bpharma|\bicsma-\b|\binfusion\b|\biomt\b|\bbiotech\b",
    "Building Automation": r"\bbms\b|\bbas\b|\bhvac\b|\bbuilding automation\b|\bbuilding management\b|\bsmart building\b|\bbacnet\b|\baccess control\b|\bphysical security\b",
}

PURDUE_RULES = {
    "L0": r"\bsensor|\bactuator|\bvalve\b|\bpump\b|\bmotor\b|\bbreaker\b|\bfield instrument|\btransmitter|\bsafety instrumented|\bsis\b|\bprocess loop\b|\bphysical process\b",
    "L1": r"\bplc\b|\bplcs\b|\brtu\b|\bcontroller|\brelay\b|\bfirmware\b|\bdcs\b|\bied\b|\bdrive\b|\bsimatic\b|\bmodicon\b|\bcontrollogix\b|\bunitronics\b|\bwago\b|\bplcnext\b|\bpac\b",
    "L2": r"\bhmi\b|\bscada\b|\bsupervisory\b|\boperator workstation\b|\bengineering workstation\b|\bwincc\b|\bfactorytalk\b|\bifix\b|\bignition\b|\bdeltav\b|\bovation\b|\bexperion\b",
    "L3": r"\bhistorian\b|\bmes\b|\bplant network\b|\bsite operations\b|\basset inventory\b|\bpassive monitoring\b|\bjump host\b|\bactive directory\b|\bpatch management\b|\bmanufacturing execution\b|\bmanagement console\b|\bedge management\b",
    "L3.5": r"\bdmz\b|\bfirewall\b|\bvpn\b|\bremote access\b|\bdata diode\b|\bunidirectional\b|\bconduit\b|\bgateway\b|\brouter\b|\bswitch\b|\bedge device\b|\bfortigate\b|\bmguard\b|\bproxy\b|\bssl-vpn\b",
    "L4/5": r"\benterprise\b|\bit/ot\b|\bit network\b|\bransomware\b|\bsupply chain\b|\bcloud\b|\berp\b|\bpolicy\b|\bregulation\b|\bdirective\b|\bcompliance\b|\bgovernance\b|\b62443\b|\b800-82\b|\bnerc cip\b|\bsec\b|\bbudget\b|\bstrategy\b|\bstandard",
}

MITRE_ICS_RULES = {
    "Initial Access": r"\binitial access\b|\bphishing\b|\bexposed\b|\binternet[- ]facing\b|\bremote code execution\b|\brce\b|\bauthentication bypass\b|\bdefault credential|\bsupply chain\b|\bexploit public\b|\bvpn\b",
    "Execution": r"\bcommand injection\b|\bcode execution\b|\bscript\b|\barbitrary code\b|\bmalicious project\b|\bpayload\b",
    "Persistence": r"\bpersistence\b|\bbackdoor\b|\brootkit\b|\bimplant\b|\bfirmware modification\b|\baccount creation\b",
    "Privilege Escalation": r"\bprivilege escalation\b|\belevation of privilege\b|\broot access\b|\badmin(?:istrator)? access\b",
    "Lateral Movement": r"\blateral movement\b|\bpivot\b|\bit[- ]to[- ]ot\b|\bremote services\b|\bjump host\b|\bshared credential",
    "Discovery": r"\bscanning\b|\breconnaissance\b|\bdiscovery\b|\basset inventory\b|\bnetwork enumeration\b|\bshodan\b",
    "Impair Process Control": r"\bimpair process\b|\bsetpoint\b|\bstop cpu\b|\bdenial of service\b|\bdos\b|\bwipe\b|\bbrick\b|\bmanipulat|\bsabotage\b|\blogic change\b|\bransomware\b",
    "Inhibit Response Function": r"\binhibit response\b|\bsafety instrumented\b|\bdisable alarm\b|\bblind\b|\btamper\b|\bkill switch\b",
    "Impact": r"\boutage\b|\bdowntime\b|\bdisruption\b|\bshutdown\b|\bblackout\b|\bloss of view\b|\bloss of control\b|\bdata leak\b|\bextortion\b",
}


# ---------------------------------------------------------------------------
# Feed Collectors
# ---------------------------------------------------------------------------

def parse_rss_or_atom(xml_bytes: bytes, source: dict[str, Any]) -> list[dict[str, Any]]:
    # Strip invalid XML control chars that occasionally appear in feeds
    cleaned = re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", xml_bytes)
    root = ET.fromstring(cleaned)
    items: list[dict[str, Any]] = []

    root_name = local_tag(root.tag)
    if root_name == "rss" or root_name == "rdf":
        nodes = [el for el in root.iter() if local_tag(el.tag) == "item"]
        for node in nodes[:MAX_ITEMS_PER_RSS]:
            title = ""
            link = ""
            desc = ""
            pub = ""
            categories: list[str] = []
            for ch in node:
                t = local_tag(ch.tag)
                val = "".join(ch.itertext()).strip()
                if t == "title" and not title:
                    title = val
                elif t == "link" and not link:
                    link = val or ch.attrib.get("href", "").strip()
                elif t in ("description", "summary", "encoded") and len(val) > len(desc):
                    desc = val
                elif t in ("pubdate", "date", "updated", "published") and not pub:
                    pub = val
                elif t == "category" and val:
                    categories.append(val)
            title = clean_text(title, 220)
            if source["id"] in ("ot-labs-watch", "ot-policy-wire"):
                pub_match = re.search(r"\s+-\s+([^-]{2,45})$", title)
                pub_label = pub_match.group(1).strip() if pub_match else source["name"]
                title = strip_source_suffix(title)
            else:
                pub_label = source["name"]
            if not title or not link:
                continue
            items.append({
                "source_id": source["id"],
                "source_name": pub_label if source["id"] in ("ot-labs-watch", "ot-policy-wire") else source["name"],
                "feed_name": source["name"],
                "pillar": source["pillar"],
                "tier": source["tier"],
                "title": title,
                "url": link.strip(),
                "summary": clean_text(desc, 420),
                "published_dt": parse_date(pub),
                "raw_tags": categories,
                "extra": {},
            })
    elif root_name == "feed":
        nodes = [el for el in root.iter() if local_tag(el.tag) == "entry"]
        for node in nodes[:MAX_ITEMS_PER_RSS]:
            title = ""
            link = ""
            desc = ""
            pub = ""
            for ch in node:
                t = local_tag(ch.tag)
                val = "".join(ch.itertext()).strip()
                if t == "title" and not title:
                    title = val
                elif t == "link":
                    href = ch.attrib.get("href", "").strip()
                    rel = ch.attrib.get("rel", "alternate").lower()
                    if href and (not link or rel == "alternate"):
                        link = href
                elif t in ("summary", "content") and len(val) > len(desc):
                    desc = val
                elif t in ("updated", "published") and not pub:
                    pub = val
            title = clean_text(title, 220)
            if not title or not link:
                continue
            items.append({
                "source_id": source["id"],
                "source_name": source["name"],
                "feed_name": source["name"],
                "pillar": source["pillar"],
                "tier": source["tier"],
                "title": title,
                "url": link,
                "summary": clean_text(desc, 420),
                "published_dt": parse_date(pub),
                "raw_tags": [],
                "extra": {},
            })
    return items


def _extract_csaf_cvss_and_cves(csaf: dict[str, Any]) -> tuple[list[str], float | None, str]:
    cves: list[str] = []
    max_cvss: float | None = None
    summary_parts: list[str] = []
    for vuln in csaf.get("vulnerabilities", []) or []:
        cve = vuln.get("cve")
        if cve and cve not in cves:
            cves.append(cve)
        for score in vuln.get("scores", []) or []:
            for key in ("cvss_v3", "cvss_v4", "cvss_v2"):
                obj = score.get(key)
                if isinstance(obj, dict) and obj.get("baseScore") is not None:
                    try:
                        val = float(obj["baseScore"])
                        if max_cvss is None or val > max_cvss:
                            max_cvss = val
                    except (TypeError, ValueError):
                        pass
        for note in vuln.get("notes", []) or []:
            if note.get("category") in ("summary", "description") and note.get("text"):
                summary_parts.append(note["text"])
                break
    if not summary_parts:
        for note in csaf.get("document", {}).get("notes", []) or []:
            if note.get("category") in ("summary", "general", "description") and note.get("text"):
                summary_parts.append(note["text"])
                break
    return cves, max_cvss, clean_text(" ".join(summary_parts[:2]), 400)


def fetch_cisa_csaf(source: dict[str, Any]) -> list[dict[str, Any]]:
    extra_headers: dict[str, str] = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        extra_headers["Authorization"] = f"Bearer {token}"

    commits = json.loads(http_get(source["url"], extra_headers=extra_headers).decode("utf-8"))
    seen_ids: list[tuple[str, datetime]] = []
    seen_set: set[str] = set()
    for c in commits:
        msg = (c.get("commit", {}) or {}).get("message", "")
        dt_raw = ((c.get("commit", {}) or {}).get("author", {}) or {}).get("date")
        dt = parse_date(dt_raw)
        for adv_id in re.findall(r"\b(ICS(?:M)?A-\d{2}-\d{3}-\d{2})\b", msg, re.I):
            up = adv_id.upper()
            if up not in seen_set:
                seen_set.add(up)
                seen_ids.append((up, dt))
        if len(seen_ids) >= 12:
            break

    items: list[dict[str, Any]] = []

    def _pull_one(pair: tuple[str, datetime]) -> dict[str, Any] | None:
        adv_id, commit_dt = pair
        yy = adv_id.split("-")[1]
        year_dir = f"20{yy}"
        raw_url = f"https://raw.githubusercontent.com/cisagov/CSAF/develop/csaf_files/OT/white/{year_dir}/{adv_id.lower()}.json"
        if adv_id.startswith("ICSMA"):
            web_url = f"https://www.cisa.gov/news-events/ics-medical-advisories/{adv_id.lower()}"
        else:
            web_url = f"https://www.cisa.gov/news-events/ics-advisories/{adv_id.lower()}"
        try:
            csaf = json.loads(http_get(raw_url, timeout=10).decode("utf-8"))
            doc = csaf.get("document", {}) or {}
            title = clean_text(doc.get("title") or adv_id, 220)
            tracking = doc.get("tracking", {}) or {}
            pub_dt = parse_date(tracking.get("current_release_date") or tracking.get("initial_release_date")) if (tracking.get("current_release_date") or tracking.get("initial_release_date")) else commit_dt
            cves, max_cvss, summary = _extract_csaf_cvss_and_cves(csaf)
            if not summary:
                summary = f"Official CISA ICS advisory {adv_id} affecting industrial control equipment."
            return {
                "source_id": source["id"],
                "source_name": source["name"],
                "feed_name": source["name"],
                "pillar": source["pillar"],
                "tier": source["tier"],
                "title": f"{adv_id}: {title}" if adv_id not in title else title,
                "url": web_url,
                "summary": summary,
                "published_dt": pub_dt,
                "raw_tags": ["CISA ICS", adv_id],
                "extra": {"advisory_id": adv_id, "cves": cves, "cvss": max_cvss, "is_advisory": True},
            }
        except Exception:
            return {
                "source_id": source["id"],
                "source_name": source["name"],
                "feed_name": source["name"],
                "pillar": source["pillar"],
                "tier": source["tier"],
                "title": f"{adv_id} Industrial Control Systems Advisory",
                "url": web_url,
                "summary": f"Updated CISA ICS CSAF advisory {adv_id}. Open advisory page for affected products and mitigations.",
                "published_dt": commit_dt,
                "raw_tags": ["CISA ICS", adv_id],
                "extra": {"advisory_id": adv_id, "cves": [], "cvss": None, "is_advisory": True},
            }

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(_pull_one, seen_ids):
            if res:
                items.append(res)
    return items


def fetch_siemens_csaf(source: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads(http_get(source["url"]).decode("utf-8"))
    entries = (data.get("feed", {}) or {}).get("entry", []) or []
    # Sort newest first by updated date
    entries.sort(key=lambda e: e.get("updated", ""), reverse=True)
    top_entries = entries[:12]

    def _pull_one(idx_entry: tuple[int, dict[str, Any]]) -> dict[str, Any] | None:
        idx, entry = idx_entry
        adv_id = str(entry.get("id", "")).strip()
        raw_title = clean_text(entry.get("title", adv_id), 220)
        pub_dt = parse_date(entry.get("updated"))
        web_url = f"https://cert-portal.siemens.com/productcert/html/{adv_id.lower()}.html" if adv_id else source["homepage"]
        csaf_url = ""
        for lnk in entry.get("link", []) or []:
            if lnk.get("rel") == "self" and str(lnk.get("href", "")).endswith(".json"):
                csaf_url = lnk["href"]
                break
        cves: list[str] = []
        max_cvss: float | None = None
        summary = f"Siemens ProductCERT security advisory {adv_id} covering industrial automation and OT systems."
        if idx < 8 and csaf_url:
            try:
                csaf = json.loads(http_get(csaf_url, timeout=8).decode("utf-8"))
                cves, max_cvss, c_sum = _extract_csaf_cvss_and_cves(csaf)
                if c_sum:
                    summary = c_sum
            except Exception:
                pass
        return {
            "source_id": source["id"],
            "source_name": source["name"],
            "feed_name": source["name"],
            "pillar": source["pillar"],
            "tier": source["tier"],
            "title": f"{adv_id}: {raw_title}" if adv_id and adv_id not in raw_title else raw_title,
            "url": web_url,
            "summary": summary,
            "published_dt": pub_dt,
            "raw_tags": ["Siemens", adv_id],
            "extra": {"advisory_id": adv_id, "cves": cves, "cvss": max_cvss, "is_advisory": True},
        }

    items: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        for res in ex.map(_pull_one, list(enumerate(top_entries))):
            if res:
                items.append(res)
    return items


def fetch_cisa_kev(source: dict[str, Any]) -> tuple[list[dict[str, Any]], set[str]]:
    data = json.loads(http_get(source["url"], timeout=18).decode("utf-8"))
    vulns = data.get("vulnerabilities", []) or []
    kev_cve_set = {str(v.get("cveID", "")).upper() for v in vulns if v.get("cveID")}
    vulns.sort(key=lambda v: v.get("dateAdded", ""), reverse=True)

    cutoff = (now_utc() - timedelta(days=45)).strftime("%Y-%m-%d")
    ot_kev_re = re.compile(
        r"\b(siemens|schneider|rockwell|honeywell|abb|emerson|yokogawa|moxa|unitronics|"
        r"cisco|fortinet|palo alto|ivanti|f5|juniper|citrix|vmware|netgear|d-link|tp-link|"
        r"hikvision|dahua|solarwinds|veeam|sap|oracle|plc|scada|ics|ot|vpn|firewall|router|"
        r"gateway|industrial|edge|iot|embedded|firmware|switch|bacnet|modbus)\b",
        re.I,
    )

    items: list[dict[str, Any]] = []
    for idx, v in enumerate(vulns):
        date_added = str(v.get("dateAdded", ""))
        cve_id = str(v.get("cveID", "")).upper()
        vendor = str(v.get("vendorProject", "")).strip()
        product = str(v.get("product", "")).strip()
        vuln_name = clean_text(v.get("vulnerabilityName", ""), 180)
        desc = clean_text(v.get("shortDescription", ""), 340)
        due = str(v.get("dueDate", ""))
        combined = f"{vendor} {product} {vuln_name} {desc}"

        is_ot_edge = bool(ot_kev_re.search(combined))
        if date_added >= cutoff and (is_ot_edge or idx < 5):
            ransom = str(v.get("knownRansomwareCampaignUse", "Unknown"))
            prefix_re = re.compile(r"^\s*" + re.escape(vendor) + r"\s*(?:" + re.escape(product) + r")?\s*", re.I)
            clean_vname = prefix_re.sub("", vuln_name).strip(" -:") or vuln_name
            title_str = f"KEV: {cve_id} {vendor} {product} - {clean_vname}" if clean_vname.lower() != product.lower() else f"KEV: {cve_id} {vendor} {product}"
            title_str = title_str.replace(" - ", ": ", 1)
            items.append({
                "source_id": source["id"],
                "source_name": source["name"],
                "feed_name": source["name"],
                "pillar": source["pillar"],
                "tier": 1 if is_ot_edge else 2,
                "title": clean_text(title_str, 220),
                "url": f"https://nvd.nist.gov/vuln/detail/{cve_id}",
                "summary": f"{desc} Federal remediation due date: {due}. Known ransomware use: {ransom}.",
                "published_dt": parse_date(date_added),
                "raw_tags": ["CISA KEV", vendor],
                "extra": {
                    "advisory_id": cve_id,
                    "cves": [cve_id],
                    "cvss": None,
                    "is_kev": True,
                    "is_advisory": True,
                    "kev_due": due,
                    "kev_ransomware": ransom,
                },
            })
        if len(items) >= 15:
            break
    return items, kev_cve_set


def fetch_source(source: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], set[str]]:
    t0 = time.monotonic()
    stype = source["type"]
    kev_set: set[str] = set()
    try:
        if stype == "rss":
            raw_bytes = http_get(source["url"])
            items = parse_rss_or_atom(raw_bytes, source)
        elif stype == "cisa_csaf":
            items = fetch_cisa_csaf(source)
        elif stype == "siemens_csaf":
            items = fetch_siemens_csaf(source)
        elif stype == "cisa_kev":
            items, kev_set = fetch_cisa_kev(source)
        else:
            raise ValueError(f"Unsupported source type: {stype}")
        latency_ms = int((time.monotonic() - t0) * 1000)
        health = {
            "id": source["id"],
            "name": source["name"],
            "pillar": source["pillar"],
            "tier": source["tier"],
            "homepage": source["homepage"],
            "status": "ok",
            "raw_count": len(items),
            "ot_count": 0,
            "latency_ms": latency_ms,
            "error": "",
        }
        return health, items, kev_set
    except Exception as exc:
        latency_ms = int((time.monotonic() - t0) * 1000)
        health = {
            "id": source["id"],
            "name": source["name"],
            "pillar": source["pillar"],
            "tier": source["tier"],
            "homepage": source["homepage"],
            "status": "error",
            "raw_count": 0,
            "ot_count": 0,
            "latency_ms": latency_ms,
            "error": clean_text(str(exc), 140),
        }
        return health, [], kev_set


# ---------------------------------------------------------------------------
# Enrichment, Filtering & Scoring
# ---------------------------------------------------------------------------

def match_dict(patterns: dict[str, str], text: str) -> list[str]:
    found: list[str] = []
    for label, pat in patterns.items():
        if re.search(pat, text, re.I):
            found.append(label)
    return found


def classify_category(item: dict[str, Any], text: str) -> str:
    extra = item.get("extra", {})
    if extra.get("is_advisory") or extra.get("is_kev"):
        return "advisories"
    if re.search(r"\b(icsa-|icsma-|ssa-\d|cve-\d{4}-\d{4,7}|advisory|vulnerability|patch|zero-day|flaw|disclosure)\b", text, re.I):
        if item["source_id"] in ("cisa-ics-csaf", "cert-vde", "siemens-productcert", "claroty-team82", "cisa-kev"):
            return "advisories"
    if re.search(r"\b(ransomware|breach|hacked|attack on|outage|disruption|cyberattack|compromised|extortion|sabotage|wiper)\b", text, re.I):
        return "incidents"
    if re.search(r"\b(62443|800-82|nerc\s*cip|oscal|cisa cpg|regulation|directive|nis2|mandate|standard|policy|framework|governance|compliance|risk assessment|purdue)\b", text, re.I):
        return "standards"
    if re.search(r"\b(apt|sandworm|volt typhoon|chernovite|electrum|cyberav3ngers|malware|campaign|threat actor|threat group|frostygoop|pipedream|botnet|telemetry)\b", text, re.I):
        return "threat-intel"
    return "research"


def enrich_and_filter(item: dict[str, Any], kev_cve_set: set[str], ref_now: datetime) -> dict[str, Any] | None:
    text = f"{item['title']} {item['summary']} {' '.join(item.get('raw_tags', []))}"
    extra = item.get("extra", {})
    tier = item["tier"]

    # Drop vendor help docs / generic release notes that slip into site searches
    if re.search(r"technical documentation|release notes|^reset a sensor token$|^glossary$|^user guide$", text, re.I):
        return None
    if re.search(r"technicaldocs\.|help\.txone\.com|/docs/", item["url"], re.I):
        return None

    # Tier 2 filtering: keep only genuine OT/ICS/critical-infrastructure/OT-vendor cyber signals
    if tier == 2 and not extra.get("is_kev"):
        has_ot = bool(OT_STRONG_RE.search(text))
        has_cyber = bool(OT_CYBER_RE.search(text))
        has_core = bool(CORE_ICS_RE.search(text))
        if item["source_id"] == "utility-dive":
            if not has_cyber:
                return None
        else:
            if not (has_core or (has_ot and has_cyber)):
                return None

    # Drop items older than 60 days so archive stays tight and current
    age_days = max(0.0, (ref_now - item["published_dt"]).total_seconds() / 86400.0)
    if age_days > 60 and not extra.get("is_kev"):
        return None

    cves = list(dict.fromkeys(
        list(extra.get("cves", [])) + [c.upper() for c in re.findall(r"\bCVE-\d{4}-\d{4,7}\b", text, re.I)]
    ))
    adv_match = re.search(r"\b(ICS(?:M)?A-\d{2}-\d{3}-\d{2}|SSA-\d{5,7}|VDE-\d{4}-\d{3,4})\b", text, re.I)
    advisory_id = extra.get("advisory_id") or (adv_match.group(1).upper() if adv_match else "")

    is_kev = bool(extra.get("is_kev")) or any(c in kev_cve_set for c in cves)
    cvss = extra.get("cvss")
    if cvss is None:
        cm = re.search(r"\bCVSS(?:\s*v?3(?:\.\d)?)?[:\s]+([0-9](?:\.[0-9])?|10(?:\.0)?)\b", text, re.I)
        if cm:
            try:
                cvss = float(cm.group(1))
            except ValueError:
                cvss = None

    vendors = match_dict(VENDORS, text)
    protocols = match_dict(PROTOCOLS, text)
    sectors = match_dict(SECTORS, text)
    if not sectors:
        sectors = ["Cross-Sector OT"]

    purdue = match_dict(PURDUE_RULES, text)
    if not purdue:
        if extra.get("is_advisory") or vendors:
            purdue = ["L1", "L2"]
        else:
            purdue = ["L3", "L4/5"]

    mitre_ics = match_dict(MITRE_ICS_RULES, text)
    category = classify_category(item, text)

    # Relevance & Priority Score (0-100)
    score = 32
    if tier == 1:
        score += 22
    if CORE_ICS_RE.search(text):
        score += 14
    if is_kev:
        score += 24
    if cvss is not None:
        if cvss >= 9.0:
            score += 20
        elif cvss >= 7.0:
            score += 12
        elif cvss >= 4.0:
            score += 5
    elif cves or advisory_id:
        score += 8
    if category == "incidents":
        score += 10
    if category == "threat-intel":
        score += 8
    if protocols:
        score += 5
    if vendors:
        score += 5
    if age_days <= 2:
        score += 12
    elif age_days <= 7:
        score += 8
    elif age_days <= 14:
        score += 3
    else:
        score -= 8
    score = max(15, min(100, int(round(score))))

    if is_kev or (cvss is not None and cvss >= 9.0) or re.search(r"\b(active exploitation|actively exploited|critical zero-day|mass exploit|power outage|blackout|water plant hack)\b", text, re.I):
        severity = "critical"
    elif (cvss is not None and cvss >= 7.0) or (category == "incidents" and CORE_ICS_RE.search(text)) or score >= 80:
        severity = "high"
    elif category in ("advisories", "threat-intel", "incidents") or score >= 60:
        severity = "elevated"
    else:
        severity = "info"

    uid_seed = f"{item['url']}|{item['title']}"
    uid = hashlib.sha1(uid_seed.encode("utf-8")).hexdigest()[:12]

    return {
        "id": uid,
        "title": item["title"],
        "url": item["url"],
        "source": item["source_name"],
        "source_id": item["source_id"],
        "feed_name": item["feed_name"],
        "pillar": item["pillar"],
        "tier": tier,
        "summary": item["summary"] or f"Published by {item['source_name']}. Open the source article for full technical details.",
        "published_iso": item["published_dt"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "published_ct": format_ct(item["published_dt"]),
        "published_ct_short": format_ct_short(item["published_dt"]),
        "published_date_ct": to_central(item["published_dt"])[0].strftime("%Y-%m-%d"),
        "age_hours": round(max(0.0, (ref_now - item["published_dt"]).total_seconds() / 3600.0), 1),
        "category": category,
        "severity": severity,
        "score": score,
        "advisory_id": advisory_id,
        "cves": cves[:8],
        "cvss": cvss,
        "is_kev": is_kev,
        "kev_due": extra.get("kev_due", ""),
        "kev_ransomware": extra.get("kev_ransomware", ""),
        "vendors": vendors[:5],
        "protocols": protocols[:5],
        "sectors": sectors[:4],
        "purdue_levels": purdue,
        "mitre_ics_tactics": mitre_ics[:4],
        "corroborated_by": [],
    }


def normalize_title_key(title: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", title.lower())
    words = [w for w in cleaned.split() if len(w) > 2 and w not in ("the", "and", "for", "with", "from", "that", "new", "alert", "update")]
    return " ".join(words[:10])


def deduplicate(stories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stories.sort(key=lambda s: (s["score"], s["published_iso"]), reverse=True)
    kept: list[dict[str, Any]] = []
    seen_urls: dict[str, dict[str, Any]] = {}
    seen_adv: dict[str, dict[str, Any]] = {}
    seen_titles: dict[str, dict[str, Any]] = {}

    for st in stories:
        url_key = st["url"].split("?")[0].rstrip("/").lower()
        t_key = normalize_title_key(st["title"])
        adv_key = st["advisory_id"].upper() if st["advisory_id"] else ""

        match: dict[str, Any] | None = None
        if url_key in seen_urls:
            match = seen_urls[url_key]
        elif adv_key and adv_key in seen_adv:
            match = seen_adv[adv_key]
        elif t_key and len(t_key) >= 18 and t_key in seen_titles:
            match = seen_titles[t_key]

        if match is not None:
            if st["source"] != match["source"] and st["source"] not in match["corroborated_by"]:
                match["corroborated_by"].append(st["source"])
            if st["is_kev"]:
                match["is_kev"] = True
            if st["cvss"] is not None and (match["cvss"] is None or st["cvss"] > match["cvss"]):
                match["cvss"] = st["cvss"]
            for cve in st["cves"]:
                if cve not in match["cves"] and len(match["cves"]) < 8:
                    match["cves"].append(cve)
            continue

        kept.append(st)
        seen_urls[url_key] = st
        if adv_key:
            seen_adv[adv_key] = st
        if t_key and len(t_key) >= 18:
            seen_titles[t_key] = st

    return kept


# ---------------------------------------------------------------------------
# Analytics & Executive Brief Synthesis
# ---------------------------------------------------------------------------

def build_brief_payload(
    stories: list[dict[str, Any]],
    source_health: list[dict[str, Any]],
    ref_now: datetime,
) -> dict[str, Any]:
    local_now, tz_abbr = to_central(ref_now)
    date_ct = local_now.strftime("%Y-%m-%d")

    # Metrics
    advisories = [s for s in stories if s["category"] == "advisories" or s["advisory_id"] or s["cves"]]
    kev_hits = [s for s in stories if s["is_kev"]]
    critical_items = [s for s in stories if s["severity"] == "critical"]
    high_items = [s for s in stories if s["severity"] == "high"]
    online_sources = [h for h in source_health if h["status"] == "ok"]
    recent_24h = [s for s in stories if s["age_hours"] <= 24]
    recent_7d = [s for s in stories if s["age_hours"] <= 168]

    # Threat Condition Index (0-100)
    raw_index = (
        20
        + min(28, len(critical_items) * 4)
        + min(22, len(kev_hits) * 5)
        + min(18, len(high_items) * 1.2)
        + min(12, len(recent_24h) * 0.6)
    )
    threat_index = int(max(18, min(98, round(raw_index))))
    if threat_index >= 78:
        threat_level = "CRITICAL"
    elif threat_index >= 58:
        threat_level = "HIGH"
    elif threat_index >= 38:
        threat_level = "ELEVATED"
    else:
        threat_level = "GUARDED"

    # 7-Day velocity series (CT calendar days)
    day_keys = [(local_now - timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(6, -1, -1)]
    velocity_map = {k: {"date": k, "label": (local_now - timedelta(days=6 - i)).strftime("%b %d").replace(" 0", " "), "total": 0, "critical_high": 0, "advisories": 0} for i, k in enumerate(day_keys)}
    for st in stories:
        dk = st["published_date_ct"]
        if dk in velocity_map:
            velocity_map[dk]["total"] += 1
            if st["severity"] in ("critical", "high"):
                velocity_map[dk]["critical_high"] += 1
            if st["category"] == "advisories":
                velocity_map[dk]["advisories"] += 1
    velocity_7d = [velocity_map[k] for k in day_keys]

    # Purdue model hit counts
    purdue_order = ["L4/5", "L3.5", "L3", "L2", "L1", "L0"]
    purdue_counts: dict[str, dict[str, Any]] = {
        lvl: {"level": lvl, "count": 0, "critical": 0, "high": 0} for lvl in purdue_order
    }
    for st in stories:
        for lvl in st["purdue_levels"]:
            if lvl in purdue_counts:
                purdue_counts[lvl]["count"] += 1
                if st["severity"] == "critical":
                    purdue_counts[lvl]["critical"] += 1
                elif st["severity"] == "high":
                    purdue_counts[lvl]["high"] += 1

    # Sector exposure counts
    sector_counter: dict[str, int] = {}
    for st in stories:
        for sec in st["sectors"]:
            sector_counter[sec] = sector_counter.get(sec, 0) + 1
    sector_counts = sorted(
        [{"name": k, "count": v} for k, v in sector_counter.items()],
        key=lambda x: x["count"],
        reverse=True,
    )

    # Protocol & MITRE ICS tactic counts
    proto_counter: dict[str, int] = {}
    mitre_counter: dict[str, int] = {}
    vendor_counter: dict[str, int] = {}
    category_counter: dict[str, int] = {}
    for st in stories:
        category_counter[st["category"]] = category_counter.get(st["category"], 0) + 1
        for p in st["protocols"]:
            proto_counter[p] = proto_counter.get(p, 0) + 1
        for m in st["mitre_ics_tactics"]:
            mitre_counter[m] = mitre_counter.get(m, 0) + 1
        for v in st["vendors"]:
            vendor_counter[v] = vendor_counter.get(v, 0) + 1

    protocol_counts = sorted([{"name": k, "count": v} for k, v in proto_counter.items()], key=lambda x: x["count"], reverse=True)[:8]
    mitre_counts = sorted([{"name": k, "count": v} for k, v in mitre_counter.items()], key=lambda x: x["count"], reverse=True)[:8]
    vendor_list = [k for k, _ in sorted(vendor_counter.items(), key=lambda x: x[1], reverse=True)]

    # Executive Takeaways (grounded strictly in real fetched items)
    top_vendor_str = ", ".join(vendor_list[:3]) if vendor_list else "major industrial vendors"
    top_sector = sector_counts[0]["name"] if sector_counts else "Cross-Sector OT"
    top_purdue = max(purdue_counts.values(), key=lambda x: x["count"])["level"] if stories else "L3"
    top_adv = next((s for s in stories if s["is_kev"] or (s["cvss"] or 0) >= 8.0), advisories[0] if advisories else None)

    takeaways = [
        f"Tracking {len(stories)} verified OT/ICS signals ({len(recent_7d)} in the past 7 days) across {len(online_sources)} of {len(source_health)} live intelligence feeds.",
        f"{len(advisories)} vendor and government advisories are active in this cycle, including {len(kev_hits)} CISA Known Exploited Vulnerability matches requiring triage.",
        f"Highest exposure clusters sit in {top_sector} and Purdue {top_purdue}, led by mentions of {top_vendor_str}.",
    ]
    if top_adv:
        tag = f"CVSS {top_adv['cvss']:.1f}" if top_adv["cvss"] is not None else ("KEV" if top_adv["is_kev"] else top_adv["source"])
        takeaways.append(f"Priority watch item: {top_adv['title']} ({tag}).")
    else:
        takeaways.append("No high-severity KEV or CVSS 8.0+ ICS advisories triggered in this snapshot.")

    headline = (
        f"{len(critical_items)} critical and {len(high_items)} high-priority OT signals across "
        f"{top_sector}, with {len(kev_hits)} KEV alerts and {len(advisories)} advisories tracked."
    )

    return {
        "schema_version": "1.0",
        "brief_date_ct": date_ct,
        "generated_at_iso": ref_now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_at_ct": format_ct(ref_now),
        "timezone": f"America/Chicago ({tz_abbr})",
        "threat_level": threat_level,
        "threat_index": threat_index,
        "headline": headline,
        "takeaways": takeaways,
        "stats": {
            "total_signals": len(stories),
            "last_24h": len(recent_24h),
            "last_7d": len(recent_7d),
            "advisories_count": len(advisories),
            "kev_count": len(kev_hits),
            "critical_count": len(critical_items),
            "high_count": len(high_items),
            "sources_online": len(online_sources),
            "sources_total": len(source_health),
            "unique_cves": len({c for s in stories for c in s["cves"]}),
        },
        "velocity_7d": velocity_7d,
        "purdue_counts": [purdue_counts[lvl] for lvl in purdue_order],
        "sector_counts": sector_counts,
        "protocol_counts": protocol_counts,
        "mitre_counts": mitre_counts,
        "category_counts": category_counter,
        "vendors": vendor_list[:20],
        "source_health": sorted(source_health, key=lambda h: (h["status"] != "ok", -h["ot_count"], h["name"])),
        "stories": stories,
    }


def render_markdown(payload: dict[str, Any]) -> str:
    st = payload["stats"]
    lines = [
        f"# MT-Lab OT Daily Brief ({payload['brief_date_ct']})",
        "",
        f"Generated: {payload['generated_at_ct']} | Threat Condition: **{payload['threat_level']} ({payload['threat_index']}/100)**",
        "",
        f"> {payload['headline']}",
        "",
        "## Snapshot",
        f"- Active OT/ICS signals: **{st['total_signals']}** ({st['last_7d']} in past 7 days)",
        f"- Advisories & CVEs: **{st['advisories_count']}** ({st['unique_cves']} unique CVEs, **{st['kev_count']}** CISA KEV matches)",
        f"- Severity split: **{st['critical_count']}** critical, **{st['high_count']}** high",
        f"- Feed health: **{st['sources_online']}/{st['sources_total']}** sources online",
        "",
        "## Executive Takeaways",
    ]
    for tk in payload["takeaways"]:
        lines.append(f"- {tk}")

    lines.extend(["", "## Top 12 Priority Briefings"])
    for item in payload["stories"][:12]:
        meta = [item["source"], item["published_ct_short"], item["severity"].upper()]
        if item["cvss"] is not None:
            meta.append(f"CVSS {item['cvss']:.1f}")
        if item["is_kev"]:
            meta.append("KEV")
        lines.append(f"- **[{item['title']}]({item['url']})** ({', '.join(meta)})")
        lines.append(f"  {item['summary']}")

    advs = [s for s in payload["stories"] if s["category"] == "advisories" or s["advisory_id"]][:15]
    if advs:
        lines.extend([
            "",
            "## ICS Advisory & KEV Watchlist",
            "| ID / CVE | Title | Vendor | CVSS | KEV | Purdue |",
            "| :--- | :--- | :--- | :--- | :--- | :--- |",
        ])
        for a in advs:
            aid = a["advisory_id"] or (a["cves"][0] if a["cves"] else "Advisory")
            vendor = ", ".join(a["vendors"][:2]) if a["vendors"] else "Multiple / ICS"
            cvss = f"{a['cvss']:.1f}" if a["cvss"] is not None else "N/A"
            kev = "Yes" if a["is_kev"] else "No"
            purdue = ", ".join(a["purdue_levels"][:2])
            title_clean = a["title"].replace("|", "/")
            lines.append(f"| {aid} | [{title_clean}]({a['url']}) | {vendor} | {cvss} | {kev} | {purdue} |")

    lines.extend(["", "## Source Health"])
    for h in payload["source_health"]:
        lines.append(f"- `{h['status'].upper()}` **{h['name']}**: {h['ot_count']} OT / {h['raw_count']} raw ({h['latency_ms']} ms)")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    t_start = time.monotonic()
    ref_now = now_utc()
    cfg = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    sources = cfg["sources"]

    source_health: list[dict[str, Any]] = []
    raw_items: list[dict[str, Any]] = []
    kev_cve_set: set[str] = set()

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futures = [ex.submit(fetch_source, s) for s in sources]
        for fut in concurrent.futures.as_completed(futures):
            health, items, kset = fut.result()
            source_health.append(health)
            raw_items.extend(items)
            kev_cve_set.update(kset)

    health_by_id = {h["id"]: h for h in source_health}
    enriched: list[dict[str, Any]] = []
    for raw in raw_items:
        item = enrich_and_filter(raw, kev_cve_set, ref_now)
        if item is not None:
            enriched.append(item)
            if item["source_id"] in health_by_id:
                health_by_id[item["source_id"]]["ot_count"] += 1

    deduped = deduplicate(enriched)[:MAX_STORIES_IN_BRIEF]
    payload = build_brief_payload(deduped, source_health, ref_now)

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    archive_file = ARCHIVE_DIR / f"{payload['brief_date_ct']}.json"
    archive_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Build archive index sorted newest first
    archive_index: list[dict[str, Any]] = []
    for p in sorted(ARCHIVE_DIR.glob("*.json"), reverse=True)[:90]:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            archive_index.append({
                "date": d.get("brief_date_ct", p.stem),
                "generated_at_ct": d.get("generated_at_ct", ""),
                "threat_level": d.get("threat_level", "ELEVATED"),
                "threat_index": d.get("threat_index", 0),
                "total_signals": d.get("stats", {}).get("total_signals", 0),
                "kev_count": d.get("stats", {}).get("kev_count", 0),
                "advisories_count": d.get("stats", {}).get("advisories_count", 0),
            })
        except Exception:
            continue

    (DATA_DIR / "latest.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    (DATA_DIR / "index.json").write_text(json.dumps(archive_index, indent=2, ensure_ascii=False), encoding="utf-8")
    (DATA_DIR / "brief-latest.md").write_text(render_markdown(payload), encoding="utf-8")

    js_bundle = (
        "window.__OT_BRIEF_DATA__ = "
        + json.dumps(payload, ensure_ascii=False)
        + ";\nwindow.__OT_ARCHIVE_INDEX__ = "
        + json.dumps(archive_index, ensure_ascii=False)
        + ";\n"
    )
    (DATA_DIR / "latest.js").write_text(js_bundle, encoding="utf-8")

    elapsed = time.monotonic() - t_start
    st = payload["stats"]
    print(f"[OT Daily Brief] Date: {payload['brief_date_ct']} | Generated: {payload['generated_at_ct']} | Elapsed: {elapsed:.1f}s")
    print(f"[OT Daily Brief] Sources online: {st['sources_online']}/{st['sources_total']} | Raw items: {len(raw_items)} | Enriched: {len(enriched)} | Final deduped: {st['total_signals']}")
    print(f"[OT Daily Brief] Threat Condition: {payload['threat_level']} ({payload['threat_index']}/100) | Advisories: {st['advisories_count']} | KEVs: {st['kev_count']} | CVEs: {st['unique_cves']}")
    print("\n--- Feed Health ---")
    for h in payload["source_health"]:
        err = f" ({h['error']})" if h["error"] else ""
        print(f"  {h['status'].upper():5s} | {h['name'][:36]:36s} | OT:{h['ot_count']:2d} / Raw:{h['raw_count']:2d} | {h['latency_ms']:4d}ms{err}")
    print("\n--- Top 10 Briefings ---")
    for i, item in enumerate(deduped[:10], 1):
        print(f"  {i:2d}. [{item['score']:2d}|{item['severity'].upper():8s}|{item['category']:12s}] {item['title'][:92]} ({item['source']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
