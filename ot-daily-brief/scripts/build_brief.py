#!/usr/bin/env python3
"""MT-Lab OT Daily Brief collector.

Standard-library Python 3 only. Collects CISA ICS advisories from the official
ICS RSS feeds and CSAF documents, vendor PSIRT feeds, OT news, and a filtered
CISA KEV slice. Builds a true daily brief (new since the previous edition),
a 24-72 hour threat meter, archive files, search index, Markdown, and an
Outlook-safe email HTML artifact.
"""

from __future__ import annotations

import concurrent.futures
import email.utils
import hashlib
import html
import json
import math
import os
import re
import socket
import ssl
import sys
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
REQUEST_TIMEOUT = 16
MAX_WORKERS = 8
MAX_ITEMS_PER_RSS = 30
MAX_ARCHIVE_AGE_DAYS = 60
MAX_CSAF_FETCH = 80
NVD_LOOKUP_CAP = 28
SSL_CTX = ssl.create_default_context()
socket.setdefaulttimeout(REQUEST_TIMEOUT)

SPAM_DOMAIN_RE = re.compile(
    r"biggo|marketscreener|globenewswire|prnewswire|businesswire|openpr|einpresswire|"
    r"benzinga|stocktitan|marketwatch|yahoo finance|seekingalpha|accesswire|newswire|"
    r"technicaldocs\.|help\.txone\.com|/docs/",
    re.I,
)
SPAM_TITLE_RE = re.compile(
    r"technical documentation|^release notes$|^reset a sensor token$|^glossary$|^user guide$|"
    r"market size|market forecast|cagr|stock price|earnings report|shares jump",
    re.I,
)
BOILERPLATE_RE = re.compile(
    r"known ransomware(?: campaign)? use:\s*\w+\.?"
    r"|federal remediation due date:[^.]*\.?"
    r"|the post .+ appeared first on .+"
    r"|appeared first on .+"
    r"|continue reading.*"
    r"|read more.*"
    r"|click here.*"
    r"|this rss feed is deprecated\.?",
    re.I,
)

ADVISORY_SOURCE_IDS = {
    "cisa-ics-rss",
    "cisa-ics-medical",
    "cisa-ics-csaf",
    "cert-vde",
    "siemens-productcert",
    "cisco-psirt",
    "paloalto-psirt",
    "fortinet-psirt",
    "claroty-team82",
    "kaspersky-ics-cert",
    "cisa-kev",
}


# ---------------------------------------------------------------------------
# Timezone helpers
# ---------------------------------------------------------------------------

def _nth_sunday(year: int, month: int, n: int) -> int:
    first = datetime(year, month, 1)
    offset = (6 - first.weekday()) % 7
    return 1 + offset + 7 * (n - 1)


def _central_tz_for_utc(dt_utc: datetime) -> timezone:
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


def _hour_12(local: datetime) -> str:
    return local.strftime("%I").lstrip("0") or "12"


def format_ct(dt: datetime) -> str:
    local, abbr = to_central(dt)
    return (
        f"{local.strftime('%b')} {local.day}, {local.year} "
        f"{_hour_12(local)}:{local.strftime('%M')} {local.strftime('%p')} {abbr}"
    )


def format_ct_short(dt: datetime) -> str:
    local, abbr = to_central(dt)
    return (
        f"{local.strftime('%b')} {local.day}, "
        f"{_hour_12(local)}:{local.strftime('%M')} {local.strftime('%p')} {abbr}"
    )


def format_ct_date(dt: datetime) -> str:
    local, _abbr = to_central(dt)
    return f"{local.strftime('%b')} {local.day}, {local.year}"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def central_noon_utc(year: int, month: int, day: int) -> datetime:
    naive = datetime(year, month, day, 12, 0, 0)
    if ZoneInfo is not None:
        try:
            local = naive.replace(tzinfo=ZoneInfo("America/Chicago"))
            return local.astimezone(timezone.utc)
        except ZoneInfoNotFoundError:
            pass
    # CST fallback is acceptable for date-only stamps; DST offset is at most one hour.
    return naive.replace(tzinfo=timezone(timedelta(hours=-6))).astimezone(timezone.utc)


def parse_date(raw: str | None) -> datetime | None:
    """Parse a timestamp. Date-only values are treated as noon Central Time.

    Undated values return None so callers can drop or flag them instead of
    pretending they were published now.
    """
    if not raw:
        return None
    text = raw.strip()
    if not text:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        year, month, day = (int(p) for p in text.split("-"))
        return central_noon_utc(year, month, day)
    try:
        parsed = email.utils.parsedate_to_datetime(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except Exception:
        pass
    iso = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso)
        if parsed.tzinfo is None:
            if parsed.hour == 0 and parsed.minute == 0 and parsed.second == 0 and "T" not in text:
                return central_noon_utc(parsed.year, parsed.month, parsed.day)
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except Exception:
        pass
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return central_noon_utc(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    return None


# ---------------------------------------------------------------------------
# HTTP and text helpers
# ---------------------------------------------------------------------------

def http_get(
    url: str,
    extra_headers: dict[str, str] | None = None,
    timeout: int = REQUEST_TIMEOUT,
    retries: int = 3,
) -> bytes:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, application/json, text/xml, text/plain;q=0.9, */*;q=0.8",
    }
    if extra_headers:
        headers.update(extra_headers)
    last_exc: Exception | None = None
    delay = 1.0
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001 - collector must keep going
            last_exc = exc
            if attempt < retries - 1:
                time.sleep(delay)
                delay *= 2
    assert last_exc is not None
    raise last_exc


def resolve_direct_url(url: str) -> str:
    if not url or "news.google.com" not in url:
        return url
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"})
        with urllib.request.urlopen(req, timeout=6, context=SSL_CTX) as resp:
            final = resp.geturl() or url
            if "news.google.com" not in final:
                return final
            body = resp.read(12000).decode("utf-8", "replace")
        canon = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)', body, re.I)
        if canon and "news.google.com" not in canon.group(1):
            return html.unescape(canon.group(1))
        refresh = re.search(r'url=(https?://[^"\'>\s]+)', body, re.I)
        if refresh and "news.google.com" not in refresh.group(1):
            return html.unescape(refresh.group(1))
    except Exception:
        return url
    return url


def clean_text(raw: str | None, max_len: int = 440) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<script[^>]*>.*?</script>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<style[^>]*>.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = BOILERPLATE_RE.sub(" ", text)
    text = text.replace("\u2014", ", ").replace(" \u2013 ", ", ").replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        cut = text[: max_len - 3].rsplit(" ", 1)[0]
        return (cut or text[: max_len - 3]).rstrip(".,;:") + "..."
    return text


def tagging_text(*parts: str) -> str:
    return clean_text(" ".join(p for p in parts if p), 4000)


def local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def strip_source_suffix(title: str) -> str:
    return re.sub(r"\s+-\s+[^-]{2,55}$", "", title).strip()


def iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Domain dictionaries
# ---------------------------------------------------------------------------

OT_STRONG_TERMS = [
    r"\bot\b", r"\bics\b", r"\bscada\b", r"\bplc\b", r"\bplcs\b", r"\brtu\b", r"\bdcs\b",
    r"\bhmi\b", r"\bbms\b", r"\bbas\b", r"\biiot\b", r"\bcyber[- ]physical\b",
    r"\boperational technology\b", r"\bindustrial control\b", r"\bindustrial automation\b",
    r"\bcritical infrastructure\b", r"\bpurdue\b", r"\biec\s*62443\b", r"\bisa\s*62443\b",
    r"\b62443\b", r"\b800-82\b", r"\bnerc\s*cip\b", r"\bsafety instrumented\b",
    r"\bmodbus\b", r"\bdnp3\b", r"\bopc\s*ua\b", r"\bprofinet\b", r"\bs7comm\b", r"\bbacnet\b",
    r"\bethernet/ip\b", r"\bsubstation\b", r"\bpower grid\b", r"\belectric grid\b",
    r"\bwater utility\b", r"\bwastewater\b", r"\bwater treatment\b", r"\bpipeline\b",
    r"\brefinery\b", r"\bchemical plant\b", r"\bcold[- ]chain\b",
    r"\bindustrial\b", r"\bmanufacturing\b", r"\bfactory\b", r"\bsmart grid\b",
    r"\bvolt typhoon\b", r"\bsandworm\b", r"\bchernovite\b", r"\belectrum\b", r"\bfrostygoop\b",
    r"\bpipedream\b", r"\bindustroyer\b", r"\btriton\b", r"\bcyberav3ngers\b",
    r"\bicsa-\d{2}-\d{3}-\d{2}\b", r"\bicsma-\d{2}-\d{3}-\d{2}\b",
    r"\bsiemens\b", r"\bschneider electric\b", r"\brockwell\b", r"\ballen[- ]bradley\b",
    r"\bhoneywell\b", r"\bemerson\b", r"\byokogawa\b", r"\bmitsubishi electric\b",
    r"\bomron\b", r"\bmoxa\b", r"\bwago\b", r"\bphoenix contact\b", r"\bhirschmann\b",
    r"\bbeckhoff\b", r"\bge vernova\b", r"\bjohnson controls\b", r"\bunitronics\b",
    r"\bhitachi energy\b", r"\bschweitzer\b", r"\binductive automation\b", r"\bignition\b",
    r"\bdragos\b", r"\bclaroty\b", r"\bnozomi\b", r"\btxone\b", r"\bwaterfall security\b",
    r"\bforescout\b", r"\benergy sector\b", r"\butility\b", r"\butilities\b",
    r"\bnuclear\b", r"\blng\b", r"\bmedical device\b",
]
OT_STRONG_RE = re.compile("|".join(OT_STRONG_TERMS), re.I)

OT_CYBER_RE = re.compile(
    r"\b(cyber|hack|hacked|hacking|hacker|malware|ransomware|vulnerabilit|exploit|breach|"
    r"attack|threat|cve-\d{4}|advisory|patch|zero-day|0-day|botnet|apt|espionage|security|"
    r"outage|resilience|compliance|nist|cisa|ransom|intrusion|phishing|backdoor)\b",
    re.I,
)

CORE_ICS_RE = re.compile(
    r"\b(plc|scada|rtu|dcs|hmi|ics|operational technology|ot cybersecurity|icsa-|icsma-|"
    r"modbus|dnp3|profinet|s7comm|opc ua|bacnet|iec\s*62443|nerc\s*cip|800-82|purdue|"
    r"siemens|schneider|rockwell|honeywell|emerson|yokogawa|moxa|wago|unitronics|"
    r"beckhoff|phoenix contact|ge vernova|hitachi energy|inductive automation|ignition|"
    r"frostygoop|pipedream|sandworm|volt typhoon|cyberav3ngers|dragos|claroty|nozomi|"
    r"txone|water utility|wastewater|substation|industrial control|safety instrumented)\b",
    re.I,
)

BOUNDARY_RE = re.compile(
    r"\b(firewall|vpn|ssl[- ]vpn|remote access|jump host|jump box|industrial dmz|"
    r"fortigate|fortios|pan-os|globalprotect|palo alto|cisco asa|secure firewall|"
    r"ivanti|citrix|pulse secure|vmware|vcenter|esxi|rdp gateway|zero trust|"
    r"unidirectional gateway|data diode|mguard|ruggedcom|scalance)\b",
    re.I,
)
BOUNDARY_STORY_RE = re.compile(
    r"\b(citrix|netscaler|ivanti|fortinet|fortigate|fortios|palo alto|pan-os|globalprotect|"
    r"vmware|vcenter|esxi|cisco asa|secure firewall|ssl[- ]vpn|jump host|industrial dmz|"
    r"data diode|mguard|ruggedcom|scalance)\b",
    re.I,
)
STORY_CYBER_RE = re.compile(
    r"\b(cyber|hack|hacked|hacking|malware|ransomware|vulnerabilit|exploit|breach|"
    r"attack|cve-\d{4}|advisory|zero-day|0-day|apt|intrusion|backdoor|kev)\b",
    re.I,
)

IT_ONLY_RE = re.compile(
    r"\b(halopsa|trellix|micollab|barracuda|netweaver|sharepoint|exchange server|"
    r"windows server|chrome|firefox|android|ios app|wordpress)\b",
    re.I,
)

VENDORS = {
    "Siemens": r"\bsiemens\b|\bsimatic\b|\bsinema\b|\bscalance\b|\bwincc\b|\bspectrum power\b|\btia portal\b|\bruggedcom\b",
    "Schneider Electric": r"\bschneider electric\b|\bmodicon\b|\becostruxure\b|\btriconex\b",
    "Rockwell Automation": r"\brockwell\b|\ballen[- ]bradley\b|\bcontrollogix\b|\bfactorytalk\b|\bcompactlogix\b|\bstratix\b",
    "Honeywell": r"\bhoneywell\b|\bexperion\b|\bfield device manager\b|\bsafety manager\b",
    "ABB": r"\babb(?: ability)?\b|\babb ability\b|\bsymphony plus\b|\b800xa\b",
    "Emerson": r"\bemerson\b|\bdeltav\b|\bovation\b|\brosemount\b",
    "Yokogawa": r"\byokogawa\b|\bcentum\b|\bprosafe\b",
    "GE Vernova": r"\bge vernova\b|\bge digital\b|\bifix\b|\bproficy\b|\bcimplicity\b|\bmark vi",
    "Mitsubishi Electric": r"\bmitsubishi electric\b|\bmelsec\b|\bgx works\b",
    "Omron": r"\bomron\b|\bsysmac\b",
    "Moxa": r"\bmoxa\b|\bedr-\b|\bmgate\b|\bnport\b",
    "WAGO": r"\bwago\b|\bpfc200\b|\bpfc100\b",
    "Phoenix Contact": r"\bphoenix contact\b|\bplcnext\b|\bfl mguard\b",
    "Johnson Controls": r"\bjohnson controls\b|\bmetasys\b|\bfacility explorer\b",
    "Hitachi Energy": r"\bhitachi energy\b|\brelion\b|\bmicroscada\b",
    "Unitronics": r"\bunitronics\b|\bvision\s*plc\b|\bunistream\b",
    "Beckhoff": r"\bbeckhoff\b|\btwincat\b",
    "Inductive Automation": r"\binductive automation\b|\bignition\b",
    "Advantech": r"\badvantech\b|\bwebaccess\b",
    "Cisco": r"\bcisco\b|\bcatalyst ie\b|\bfirepower\b|\basa\b|\bmeraki\b",
    "Fortinet": r"\bfortinet\b|\bfortigate\b|\bfortios\b",
    "Palo Alto": r"\bpalo alto\b|\bpan-os\b|\bglobalprotect\b",
    "Broadcom / VMware": r"\bvmware\b|\bvcenter\b|\besxi\b",
    "Ivanti": r"\bivanti\b",
    "Dragos": r"\bdragos\b",
    "Claroty": r"\bclaroty\b|\bteam82\b",
    "Nozomi Networks": r"\bnozomi\b",
}

PROTOCOLS = {
    "Modbus": r"\bmodbus\b",
    "EtherNet/IP": r"\bethernet/ip\b|\benip\b|\bcip protocol\b|\bcommon industrial protocol\b",
    "PROFINET": r"\bprofinet\b|\bprofibus\b",
    "S7comm": r"\bs7comm\b|\bs7-1200\b|\bs7-1500\b|\bs7-300\b|\bs7-400\b",
    "DNP3": r"\bdnp3\b",
    "OPC UA": r"\bopc[- ]?ua\b|\bopc[- ]?da\b",
    "IEC 61850": r"\biec\s*61850\b|\bgoose messaging\b",
    "IEC 104": r"\biec\s*104\b|\biec\s*60870\b",
    "BACnet": r"\bbacnet\b",
    "MQTT": r"\bmqtt\b|\bsparkplug\b",
}

SECTORS = {
    "Energy & Grid": r"\benergy sector\b|\bpower grid\b|\belectric grid\b|\bsubstation\b|\butilit(?:y|ies)\b|\bnerc\b|\bnuclear\b|\bsmart grid\b",
    "Manufacturing": r"\bmanufactur|\bfactory\b|\bindustrial automation\b|\bautomotive plant\b|\bsemiconductor\b|\bplant floor\b",
    "Water & Wastewater": r"\bwater utility\b|\bwastewater\b|\bwater treatment\b|\bunitronics\b|\bpump station\b",
    "Oil, Gas & Chemical": r"\bpipeline\b|\brefiner|\bpetrochem|\bchemical plant\b|\blng\b|\boil and gas\b|\boil & gas\b",
    "Logistics & Cold-Chain": r"\blogistics\b|\bwarehouse\b|\bdistribution center\b|\bcold[- ]chain\b|\bmaritime\b|\bfreight\b|\brail cyber|\baviation cyber",
    "Healthcare & Pharma": r"\bhealthcare\b|\bhospital\b|\bmedical device\b|\bicsma-\b|\binfusion\b|\bpharma",
    "Building Automation": r"\bbuilding automation\b|\bbuilding management\b|\bhvac\b|\bbacnet\b|\bmetasys\b",
}

PURDUE_RULES = {
    "L0": r"\bsensor|\bactuator|\bvalve\b|\bfield instrument|\bsafety instrumented|\bsis\b|\bphysical process\b",
    "L1": r"\bplc\b|\bplcs\b|\brtu\b|\bcontroller|\bdcs\b|\bied\b|\bsimatic\b|\bmodicon\b|\bcontrollogix\b|\bunitronics\b|\bwago\b|\bplcnext\b",
    "L2": r"\bhmi\b|\bscada\b|\bsupervisory\b|\bengineering workstation\b|\bwincc\b|\bfactorytalk\b|\bignition\b|\bdeltav\b|\bexperion\b",
    "L3": r"\bhistorian\b|\bmes\b|\bplant network\b|\bjump host\b|\bmanufacturing execution\b",
    "L3.5": r"\bdmz\b|\bfirewall\b|\bvpn\b|\bremote access\b|\bdata diode\b|\bunidirectional\b|\bfortigate\b|\bmguard\b|\bssl-vpn\b",
    "L4/5": r"\benterprise\b|\bit/ot\b|\bransomware\b|\bcloud\b|\berp\b|\bpolicy\b|\bregulation\b|\bcompliance\b|\b62443\b|\b800-82\b|\bnerc cip\b",
}

MITRE_ICS_RULES = {
    "Initial Access": r"\binitial access\b|\bphishing\b|\binternet[- ]facing\b|\bremote code execution\b|\bauthentication bypass\b|\bdefault credential",
    "Execution": r"\bcommand injection\b|\bcode execution\b|\barbitrary code\b|\bmalicious project\b",
    "Persistence": r"\bpersistence\b|\bbackdoor\b|\brootkit\b|\bimplant\b|\bfirmware modification\b",
    "Privilege Escalation": r"\bprivilege escalation\b|\belevation of privilege\b|\broot access\b",
    "Lateral Movement": r"\blateral movement\b|\bit[- ]to[- ]ot\b|\bjump host\b|\bshared credential",
    "Discovery": r"\bscanning\b|\breconnaissance\b|\bnetwork enumeration\b|\bshodan\b",
    "Impair Process Control": r"\bimpair process\b|\bsetpoint\b|\bstop cpu\b|\blogic change\b|\bmanipulat(?:e|ion) (?:the )?process\b",
    "Inhibit Response Function": r"\binhibit response\b|\bsafety instrumented\b|\bdisable alarm\b",
    "Impact": r"\boutage\b|\bdowntime\b|\bdisruption\b|\bshutdown\b|\bblackout\b|\bloss of view\b|\bloss of control\b|\bextortion\b",
}


def match_dict(patterns: dict[str, str], text: str) -> list[str]:
    return [label for label, pat in patterns.items() if re.search(pat, text, re.I)]


# ---------------------------------------------------------------------------
# Feed collectors
# ---------------------------------------------------------------------------

def parse_rss_or_atom(xml_bytes: bytes, source: dict[str, Any]) -> list[dict[str, Any]]:
    cleaned = re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", xml_bytes)
    root = ET.fromstring(cleaned)
    items: list[dict[str, Any]] = []
    is_gn = bool(source.get("google_news"))
    root_name = local_tag(root.tag)

    def add_item(title: str, link: str, desc: str, pub: str, categories: list[str], source_name: str) -> None:
        title = clean_text(title, 220)
        if not title or not link:
            return
        if "deprecated" in title.lower():
            return
        published = parse_date(pub)
        items.append({
            "source_id": source["id"],
            "source_name": source_name,
            "feed_name": source["name"],
            "pillar": source["pillar"],
            "tier": source["tier"],
            "kind_hint": source.get("kind", "story"),
            "title": title,
            "url": link.strip(),
            "summary": clean_text(desc, 440),
            "published_dt": published,
            "undated": published is None,
            "raw_tags": categories,
            "extra": {},
        })

    if root_name in ("rss", "rdf"):
        nodes = [el for el in root.iter() if local_tag(el.tag) == "item"]
        for node in nodes[:MAX_ITEMS_PER_RSS]:
            title = link = desc = pub = gn_pub = ""
            categories: list[str] = []
            for ch in node:
                tag = local_tag(ch.tag)
                val = "".join(ch.itertext()).strip()
                if tag == "title" and not title:
                    title = val
                elif tag == "link" and not link:
                    link = val or ch.attrib.get("href", "").strip()
                elif tag in ("description", "summary", "encoded") and len(val) > len(desc):
                    desc = val
                elif tag in ("pubdate", "date", "updated", "published") and not pub:
                    pub = val
                elif tag == "category" and val:
                    categories.append(val)
                elif tag == "source" and val:
                    gn_pub = val
            if is_gn:
                if not gn_pub:
                    pub_match = re.search(r"\s+-\s+([^-]{2,55})$", title)
                    gn_pub = pub_match.group(1).strip() if pub_match else source["name"]
                title = strip_source_suffix(title)
                summary_clean = clean_text(desc, 440)
                if summary_clean.lower().startswith(title.lower()[:40]):
                    summary_clean = ""
                add_item(title, link, summary_clean, pub, categories, gn_pub)
            else:
                add_item(title, link, desc, pub, categories, source["name"])
    elif root_name == "feed":
        nodes = [el for el in root.iter() if local_tag(el.tag) == "entry"]
        for node in nodes[:MAX_ITEMS_PER_RSS]:
            title = link = desc = pub = ""
            for ch in node:
                tag = local_tag(ch.tag)
                val = "".join(ch.itertext()).strip()
                if tag == "title" and not title:
                    title = val
                elif tag == "link":
                    href = ch.attrib.get("href", "").strip()
                    rel = ch.attrib.get("rel", "alternate").lower()
                    if href and (not link or rel == "alternate"):
                        link = href
                elif tag in ("summary", "content") and len(val) > len(desc):
                    desc = val
                elif tag in ("updated", "published") and not pub:
                    pub = val
            add_item(title, link, desc, pub, [], source["name"])
    return items


def _walk_csaf_products(node: Any, vendors: list[str], products: list[str]) -> None:
    if isinstance(node, dict):
        category = str(node.get("category") or "")
        name = str(node.get("name") or "").strip()
        if category == "vendor" and name and name not in vendors:
            vendors.append(name)
        if category in ("product_name", "product_family") and name and name not in products:
            products.append(name)
        product = node.get("product")
        if isinstance(product, dict):
            pname = str(product.get("name") or "").strip()
            if pname and pname not in products:
                products.append(pname)
        for child in node.get("branches") or []:
            _walk_csaf_products(child, vendors, products)
    elif isinstance(node, list):
        for child in node:
            _walk_csaf_products(child, vendors, products)


def extract_csaf_fields(csaf: dict[str, Any]) -> dict[str, Any]:
    cves: list[str] = []
    max_cvss: float | None = None
    summary_parts: list[str] = []
    remediations: list[str] = []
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
        for rem in vuln.get("remediations", []) or []:
            detail = clean_text(rem.get("details") or "", 280)
            if detail and detail not in remediations:
                remediations.append(detail)
    if not summary_parts:
        for note in csaf.get("document", {}).get("notes", []) or []:
            if note.get("category") in ("summary", "general", "description") and note.get("text"):
                summary_parts.append(note["text"])
                break
    vendors: list[str] = []
    products: list[str] = []
    _walk_csaf_products((csaf.get("product_tree") or {}).get("branches"), vendors, products)
    tracking = (csaf.get("document") or {}).get("tracking") or {}
    initial = tracking.get("initial_release_date") or ""
    current = tracking.get("current_release_date") or initial
    status = "updated" if initial and current and str(initial)[:10] != str(current)[:10] else "new"
    return {
        "cves": cves,
        "cvss": max_cvss,
        "summary": clean_text(" ".join(summary_parts[:2]), 400),
        "vendors": vendors[:4],
        "products": products[:6],
        "fixed_versions": remediations[:3],
        "first_published_raw": initial,
        "updated_raw": current,
        "advisory_status": status,
        "title": clean_text((csaf.get("document") or {}).get("title") or "", 220),
    }


def _csaf_url_for_id(adv_id: str) -> str:
    yy = adv_id.split("-")[1]
    return (
        "https://raw.githubusercontent.com/cisagov/CSAF/develop/csaf_files/OT/white/"
        f"20{yy}/{adv_id.lower()}.json"
    )


def _cisa_web_url(adv_id: str) -> str:
    if adv_id.upper().startswith("ICSMA"):
        return f"https://www.cisa.gov/news-events/ics-medical-advisories/{adv_id.lower()}"
    return f"https://www.cisa.gov/news-events/ics-advisories/{adv_id.lower()}"


def fetch_cisa_ics_rss(source: dict[str, Any]) -> list[dict[str, Any]]:
    rss_items = parse_rss_or_atom(http_get(source["url"]), source)
    by_id: dict[str, dict[str, Any]] = {}
    for item in rss_items:
        match = re.search(r"(icsa-\d{2}-\d{3}-\d{2}|icsma-\d{2}-\d{3}-\d{2})", item["url"] + " " + item["title"], re.I)
        if not match:
            continue
        adv_id = match.group(1).upper()
        item["extra"] = {"advisory_id": adv_id, "is_advisory": True, "cves": [], "cvss": None}
        item["kind_hint"] = "advisory"
        item["url"] = _cisa_web_url(adv_id)
        by_id[adv_id] = item

    # CSAF index fills recent advisories the RSS window might miss and supplies enrichment.
    # Medical advisories stay on their own RSS so the two CISA sources do not double-fetch.
    if source.get("csaf_index"):
      try:
        index_text = http_get(source["csaf_index"]).decode("utf-8", "replace")
        recent_ids: list[str] = []
        for line in index_text.splitlines():
            match = re.search(r"(icsa-\d{2}-\d{3}-\d{2}|icsma-\d{2}-\d{3}-\d{2})", line, re.I)
            if not match:
                continue
            adv_id = match.group(1).upper()
            if source.get("medical") and not adv_id.startswith("ICSMA"):
                continue
            if not source.get("medical") and adv_id.startswith("ICSMA"):
                continue
            year = 2000 + int(adv_id.split("-")[1])
            if year < now_utc().year - 1:
                continue
            if adv_id not in recent_ids:
                recent_ids.append(adv_id)
            if len(recent_ids) >= MAX_CSAF_FETCH:
                break
        for adv_id in recent_ids:
            if adv_id not in by_id:
                by_id[adv_id] = {
                    "source_id": source["id"],
                    "source_name": source["name"],
                    "feed_name": source["name"],
                    "pillar": source["pillar"],
                    "tier": source["tier"],
                    "kind_hint": "advisory",
                    "title": adv_id,
                    "url": _cisa_web_url(adv_id),
                    "summary": "",
                    "published_dt": None,
                    "undated": True,
                    "raw_tags": ["CISA ICS", adv_id],
                    "extra": {"advisory_id": adv_id, "is_advisory": True, "cves": [], "cvss": None},
                }
      except Exception:
        pass

    def enrich_one(item: dict[str, Any]) -> dict[str, Any]:
        adv_id = item["extra"]["advisory_id"]
        try:
            csaf = json.loads(http_get(_csaf_url_for_id(adv_id), timeout=12).decode("utf-8"))
            fields = extract_csaf_fields(csaf)
            title = fields["title"] or item["title"]
            item["title"] = f"{adv_id}: {title}" if adv_id not in title else title
            if fields["summary"]:
                item["summary"] = fields["summary"]
            first_dt = parse_date(fields["first_published_raw"])
            updated_dt = parse_date(fields["updated_raw"])
            item["published_dt"] = updated_dt or first_dt or item.get("published_dt")
            item["undated"] = item["published_dt"] is None
            item["extra"].update({
                "cves": fields["cves"],
                "cvss": fields["cvss"],
                "csaf_vendors": fields["vendors"],
                "products": fields["products"],
                "fixed_versions": fields["fixed_versions"],
                "first_published_raw": fields["first_published_raw"],
                "updated_raw": fields["updated_raw"],
                "advisory_status": fields["advisory_status"],
            })
            item["raw_tags"] = ["CISA ICS", adv_id] + fields["vendors"][:2]
        except Exception:
            if not item.get("summary"):
                item["summary"] = f"Official CISA ICS advisory {adv_id}."
        return item

    items = list(by_id.values())
    # Keep CSAF-only items that fall inside the archive window after enrichment.
    enriched: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for result in pool.map(enrich_one, items):
            enriched.append(result)
    cutoff = now_utc() - timedelta(days=MAX_ARCHIVE_AGE_DAYS)
    kept = []
    for item in enriched:
        dt = item.get("published_dt")
        if dt is None or dt >= cutoff:
            kept.append(item)
    return kept


def fetch_siemens_csaf(source: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads(http_get(source["url"]).decode("utf-8"))
    entries = (data.get("feed", {}) or {}).get("entry", []) or []
    entries.sort(key=lambda e: e.get("updated", ""), reverse=True)
    top_entries = entries[:18]

    def pull_one(entry: dict[str, Any]) -> dict[str, Any] | None:
        adv_id = str(entry.get("id", "")).strip()
        raw_title = clean_text(entry.get("title", adv_id), 220)
        pub_dt = parse_date(entry.get("updated"))
        web_url = (
            f"https://cert-portal.siemens.com/productcert/html/{adv_id.lower()}.html"
            if adv_id else source["homepage"]
        )
        csaf_url = ""
        for lnk in entry.get("link", []) or []:
            if lnk.get("rel") == "self" and str(lnk.get("href", "")).endswith(".json"):
                csaf_url = lnk["href"]
                break
        extra: dict[str, Any] = {
            "advisory_id": adv_id,
            "cves": [],
            "cvss": None,
            "is_advisory": True,
            "advisory_status": "new",
        }
        summary = f"Siemens ProductCERT security advisory {adv_id}."
        if csaf_url:
            try:
                csaf = json.loads(http_get(csaf_url, timeout=10).decode("utf-8"))
                fields = extract_csaf_fields(csaf)
                extra.update({
                    "cves": fields["cves"],
                    "cvss": fields["cvss"],
                    "products": fields["products"],
                    "fixed_versions": fields["fixed_versions"],
                    "first_published_raw": fields["first_published_raw"],
                    "updated_raw": fields["updated_raw"],
                    "advisory_status": fields["advisory_status"],
                    "csaf_vendors": ["Siemens"],
                })
                if fields["summary"]:
                    summary = fields["summary"]
                if fields["updated_raw"]:
                    pub_dt = parse_date(fields["updated_raw"]) or pub_dt
            except Exception:
                pass
        return {
            "source_id": source["id"],
            "source_name": source["name"],
            "feed_name": source["name"],
            "pillar": source["pillar"],
            "tier": source["tier"],
            "kind_hint": "advisory",
            "title": f"{adv_id}: {raw_title}" if adv_id and adv_id not in raw_title else raw_title,
            "url": web_url,
            "summary": summary,
            "published_dt": pub_dt,
            "undated": pub_dt is None,
            "raw_tags": ["Siemens", adv_id],
            "extra": extra,
        }

    items: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for result in pool.map(pull_one, top_entries):
            if result:
                items.append(result)
    return items


def classify_kev_bucket(vendor: str, product: str, name: str, desc: str) -> str | None:
    combined = f"{vendor} {product} {name} {desc}"
    if CORE_ICS_RE.search(combined) or re.search(
        r"\b(siemens|schneider|rockwell|honeywell|abb|emerson|yokogawa|moxa|unitronics|"
        r"plc|scada|ics|hmi|rtu|dcs|modbus|bacnet|industrial|ignition)\b",
        combined,
        re.I,
    ):
        return "core_ot"
    if BOUNDARY_RE.search(combined) or re.search(
        r"\b(cisco|fortinet|palo alto|ivanti|citrix|vmware|f5|juniper|vpn|firewall|"
        r"router|gateway|edge)\b",
        combined,
        re.I,
    ):
        return "boundary"
    return None


def fetch_cisa_kev(source: dict[str, Any]) -> tuple[list[dict[str, Any]], set[str]]:
    data = json.loads(http_get(source["url"], timeout=20).decode("utf-8"))
    vulns = data.get("vulnerabilities", []) or []
    kev_cve_set = {str(v.get("cveID", "")).upper() for v in vulns if v.get("cveID")}
    vulns.sort(key=lambda v: v.get("dateAdded", ""), reverse=True)
    cutoff = (now_utc() - timedelta(days=MAX_ARCHIVE_AGE_DAYS)).strftime("%Y-%m-%d")

    items: list[dict[str, Any]] = []
    for vuln in vulns:
        date_added = str(vuln.get("dateAdded", ""))
        if date_added < cutoff:
            continue
        cve_id = str(vuln.get("cveID", "")).upper()
        vendor = str(vuln.get("vendorProject", "")).strip()
        product = str(vuln.get("product", "")).strip()
        vuln_name = clean_text(vuln.get("vulnerabilityName", ""), 180)
        desc = clean_text(vuln.get("shortDescription", ""), 340)
        due = str(vuln.get("dueDate", ""))
        bucket = classify_kev_bucket(vendor, product, vuln_name, desc)
        if bucket is None:
            continue
        ransom = str(vuln.get("knownRansomwareCampaignUse", "Unknown"))
        title_str = f"KEV: {cve_id} {vendor} {product}: {vuln_name}"
        items.append({
            "source_id": source["id"],
            "source_name": source["name"],
            "feed_name": source["name"],
            "pillar": source["pillar"],
            "tier": 1 if bucket == "core_ot" else 2,
            "kind_hint": "advisory",
            "title": clean_text(title_str, 220),
            "url": f"https://www.cisa.gov/known-exploited-vulnerabilities-catalog?search_api_fulltext={cve_id}",
            "summary": desc,
            "published_dt": parse_date(date_added),
            "undated": not date_added,
            "raw_tags": ["CISA KEV", vendor, product],
            "extra": {
                "advisory_id": cve_id,
                "cves": [cve_id],
                "cvss": None,
                "is_kev": True,
                "is_advisory": True,
                "kev_due": due,
                "kev_ransomware": ransom,
                "csaf_vendors": [vendor] if vendor else [],
                "products": [product] if product else [],
                "ot_class_hint": bucket,
                "advisory_status": "new",
                "first_published_raw": date_added,
                "updated_raw": date_added,
            },
        })
        if len(items) >= 25:
            break
    return items, kev_cve_set


def fetch_source(source: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], set[str]]:
    t0 = time.monotonic()
    stype = source["type"]
    kev_set: set[str] = set()
    try:
        if stype == "rss":
            items = parse_rss_or_atom(http_get(source["url"]), source)
        elif stype == "cisa_ics_rss":
            items = fetch_cisa_ics_rss(source)
        elif stype == "siemens_csaf":
            items = fetch_siemens_csaf(source)
        elif stype == "cisa_kev":
            items, kev_set = fetch_cisa_kev(source)
        else:
            raise ValueError(f"Unsupported source type: {stype}")
        newest = None
        for item in items:
            dt = item.get("published_dt")
            if dt and (newest is None or dt > newest):
                newest = dt
        health = {
            "id": source["id"],
            "name": source["name"],
            "pillar": source["pillar"],
            "tier": source["tier"],
            "kind": source.get("kind", "story"),
            "homepage": source["homepage"],
            "status": "ok",
            "raw_count": len(items),
            "ot_count": 0,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "error": "",
            "newest_item_iso": iso_z(newest) if newest else "",
            "newest_item_ct": format_ct_date(newest) if newest else "",
            "stale": bool(newest and (now_utc() - newest).days >= 21),
            "required": bool(source.get("required")),
        }
        return health, items, kev_set
    except Exception as exc:
        health = {
            "id": source["id"],
            "name": source["name"],
            "pillar": source["pillar"],
            "tier": source["tier"],
            "kind": source.get("kind", "story"),
            "homepage": source["homepage"],
            "status": "error",
            "raw_count": 0,
            "ot_count": 0,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "error": clean_text(str(exc), 140),
            "newest_item_iso": "",
            "newest_item_ct": "",
            "stale": False,
            "required": bool(source.get("required")),
        }
        return health, [], kev_set


# ---------------------------------------------------------------------------
# Enrichment, filtering, ranking
# ---------------------------------------------------------------------------

def classify_category(kind: str, text: str) -> str:
    if kind == "advisory":
        return "advisories"
    if re.search(r"\b(ransomware|breach|hacked|hit by|cyberattack|attack on|outage|disruption|compromised|extortion|sabotage|wiper)\b", text, re.I):
        return "incidents"
    if re.search(r"\b(62443|800-82|nerc\s*cip|regulation|directive|nis2|mandate|standards?|policy|framework|governance|compliance)\b", text, re.I):
        return "standards"
    if re.search(r"\b(apt|sandworm|volt typhoon|malware|campaign|threat actor|frostygoop|pipedream|botnet)\b", text, re.I):
        return "threat-intel"
    return "research"


def classify_ot_class(item: dict[str, Any], text: str, kind: str) -> str:
    hint = (item.get("extra") or {}).get("ot_class_hint")
    if hint in ("core_ot", "boundary", "it"):
        return hint
    source_id = item.get("source_id", "")
    if source_id in {"cisa-ics-rss", "cisa-ics-medical", "cert-vde", "siemens-productcert", "claroty-team82", "kaspersky-ics-cert"}:
        return "core_ot"
    if CORE_ICS_RE.search(text) or OT_STRONG_RE.search(text):
        if BOUNDARY_RE.search(text) and not CORE_ICS_RE.search(text):
            return "boundary"
        return "core_ot"
    if BOUNDARY_RE.search(text) or source_id in {"cisco-psirt", "paloalto-psirt", "fortinet-psirt"}:
        return "boundary"
    if kind == "advisory":
        return "boundary"
    return "it"


def what_it_means(item: dict[str, Any]) -> str:
    if item.get("is_kev") and item.get("ot_class") == "core_ot":
        due = item.get("kev_due") or "the KEV due date"
        return f"Confirm whether this product is in our estate and remediate or isolate it before {due}."
    if item.get("is_kev"):
        return "Treat this as an actively exploited boundary or remote-access risk and verify exposure on IT/OT paths."
    if item.get("category") == "incidents":
        return "Check whether the named vendor, site type, or sector overlaps our operations and watch for related indicators."
    if item.get("kind") == "advisory" and (item.get("cvss") or 0) >= 9:
        return "Inventory affected versions and apply the vendor fix or compensating control in the next maintenance window."
    if item.get("kind") == "advisory":
        return "Match the advisory against the asset inventory and note any unpatched or internet-reachable instances."
    if item.get("category") == "standards":
        return "Review whether this guidance changes compliance evidence, vendor requirements, or operating procedures."
    if item.get("category") == "threat-intel":
        return "Compare the reported tradecraft with our detections on remote access, engineering workstations, and controllers."
    return "Skim for operational relevance and keep the source link with the daily notes."


def enrich_and_filter(item: dict[str, Any], kev_cve_set: set[str], ref_now: datetime) -> dict[str, Any] | None:
    src_url_blob = f"{item.get('source_name', '')} {item.get('url', '')}"
    if SPAM_DOMAIN_RE.search(src_url_blob) or SPAM_TITLE_RE.search(item.get("title", "")):
        return None

    extra = item.get("extra", {}) or {}
    text = tagging_text(item.get("title", ""), item.get("summary", ""), " ".join(item.get("raw_tags", [])))
    tier = item["tier"]
    source_id = item["source_id"]

    is_advisory = (
        source_id in ADVISORY_SOURCE_IDS
        or bool(extra.get("is_advisory"))
        or bool(extra.get("is_kev"))
        or item.get("kind_hint") == "advisory"
    )
    kind = "advisory" if is_advisory else "story"

    # Light relevance check on every feed, including tier 1.
    if not extra.get("is_kev") and source_id not in {"cisa-ics-rss", "cisa-ics-medical", "siemens-productcert", "cert-vde"}:
        has_ot = bool(OT_STRONG_RE.search(text) or CORE_ICS_RE.search(text))
        has_cyber = bool(OT_CYBER_RE.search(text))
        has_boundary = bool((BOUNDARY_STORY_RE if kind == "story" else BOUNDARY_RE).search(text))
        story_cyber = bool(STORY_CYBER_RE.search(text))
        if source_id == "utility-dive":
            if not (has_cyber or story_cyber):
                return None
        elif source_id in {"cisco-psirt", "paloalto-psirt", "fortinet-psirt"}:
            if not (has_ot or bool(BOUNDARY_RE.search(text))):
                return None
        elif kind == "story" and not (has_ot or (has_boundary and story_cyber)):
            return None
        elif kind != "story" and not (has_ot or has_boundary):
            return None

    published = item.get("published_dt")
    undated = published is None
    if undated:
        return None
    age_days = max(0.0, (ref_now - published).total_seconds() / 86400.0)
    if age_days > MAX_ARCHIVE_AGE_DAYS and not extra.get("is_kev"):
        return None

    cves = list(dict.fromkeys(
        list(extra.get("cves", [])) + [c.upper() for c in re.findall(r"\bCVE-\d{4}-\d{4,7}\b", text, re.I)]
    ))
    adv_match = re.search(r"\b(ICS(?:M)?A-\d{2}-\d{3}-\d{2}|SSA-\d{5,7}|VDE-\d{4}-\d{3,4})\b", text + " " + item.get("url", ""), re.I)
    advisory_id = extra.get("advisory_id") or (adv_match.group(1).upper() if adv_match else "")

    is_kev = bool(extra.get("is_kev")) or any(c in kev_cve_set for c in cves)
    cvss = extra.get("cvss")
    if cvss is None:
        cm = re.search(r"\bCVSS(?:\s*v?[234](?:\.\d)?)?[:\s]+([0-9](?:\.[0-9])?|10(?:\.0)?)\b", text, re.I)
        if cm:
            try:
                cvss = float(cm.group(1))
            except ValueError:
                cvss = None

    vendors = list(dict.fromkeys((extra.get("csaf_vendors") or []) + match_dict(VENDORS, text)))
    products = list(extra.get("products") or [])
    protocols = match_dict(PROTOCOLS, text)
    sectors = match_dict(SECTORS, text)
    purdue = match_dict(PURDUE_RULES, text)
    purdue_inferred = False
    if not purdue:
        purdue = ["Unknown"]
        purdue_inferred = True
    mitre_ics = match_dict(MITRE_ICS_RULES, text)
    category = classify_category(kind, text)
    ot_class = classify_ot_class(item, text, kind)

    score = 30
    if ot_class == "core_ot":
        score += 18
    elif ot_class == "boundary":
        score += 10
    if CORE_ICS_RE.search(text):
        score += 10
    if is_kev:
        score += 22
    if cvss is not None:
        if cvss >= 9.0:
            score += 18
        elif cvss >= 7.0:
            score += 11
        elif cvss >= 4.0:
            score += 4
    elif cves or advisory_id:
        score += 6
    if category == "incidents":
        score += 16
    if category == "threat-intel":
        score += 8
    if protocols:
        score += 3
    if vendors:
        score += 4
    # Gradual age penalty so a high-impact older incident can still outrank a fresh low-impact blog.
    score -= min(22.0, age_days * 2.4)
    score = max(12, min(100, int(round(score))))

    if is_kev or (cvss is not None and cvss >= 9.0) or re.search(
        r"\b(active exploitation|actively exploited|critical zero-day|mass exploit|power outage|blackout)\b",
        text,
        re.I,
    ):
        severity = "critical"
    elif (cvss is not None and cvss >= 7.0) or (category == "incidents" and ot_class != "it") or score >= 78:
        severity = "high"
    elif category in ("advisories", "threat-intel", "incidents") or score >= 58:
        severity = "elevated"
    else:
        severity = "info"

    first_dt = parse_date(extra.get("first_published_raw")) or published
    updated_dt = parse_date(extra.get("updated_raw")) or published
    summary = item.get("summary") or ""
    if not summary or summary.lower().startswith(item["title"].lower()[:40]):
        summary = f"Source: {item['source_name']}. Open the original report for the full details."
    word_count = len((item["title"] + " " + summary).split())
    uid = hashlib.sha1(f"{item['url']}|{item['title']}".encode("utf-8")).hexdigest()[:12]

    record = {
        "id": uid,
        "kind": kind,
        "title": item["title"],
        "url": item["url"],
        "source": item["source_name"],
        "source_id": source_id,
        "feed_name": item["feed_name"],
        "pillar": item["pillar"],
        "tier": tier,
        "summary": summary,
        "read_minutes": max(1, min(4, math.ceil(word_count / 35))),
        "published_iso": iso_z(published),
        "published_ct": format_ct(published),
        "published_ct_short": format_ct_short(published),
        "published_date_ct": to_central(published)[0].strftime("%Y-%m-%d"),
        "published_date_label": format_ct_date(first_dt),
        "first_published_iso": iso_z(first_dt),
        "first_published_ct": format_ct_date(first_dt),
        "updated_iso": iso_z(updated_dt),
        "updated_ct": format_ct_date(updated_dt),
        "age_hours": round(max(0.0, (ref_now - published).total_seconds() / 3600.0), 1),
        "category": category,
        "severity": severity,
        "score": score,
        "advisory_id": advisory_id,
        "cves": cves[:8],
        "cvss": cvss,
        "epss": None,
        "epss_percentile": None,
        "is_kev": is_kev,
        "kev_due": extra.get("kev_due", ""),
        "kev_ransomware": extra.get("kev_ransomware", ""),
        "vendors": vendors[:5],
        "products": products[:6],
        "fixed_versions": extra.get("fixed_versions") or [],
        "advisory_status": extra.get("advisory_status") or ("updated" if first_dt.date() != updated_dt.date() else "new"),
        "protocols": protocols[:5],
        "sectors": sectors[:4],
        "purdue_levels": purdue,
        "purdue_inferred": purdue_inferred,
        "mitre_ics_tactics": mitre_ics[:4],
        "mitre_inferred": bool(mitre_ics),
        "ot_class": ot_class,
        "corroborated_by": [],
        "undated": False,
    }
    record["what_it_means"] = what_it_means(record)
    return record


def normalize_title_key(title: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", title.lower())
    words = [w for w in cleaned.split() if len(w) > 2 and w not in ("the", "and", "for", "with", "from", "that", "new", "alert", "update")]
    return " ".join(words[:10])


def rank_key(item: dict[str, Any]) -> tuple:
    return (int(item.get("score") or 0), item.get("published_iso") or "")


def deduplicate(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def richness(item: dict[str, Any]) -> tuple:
        return (
            1 if item.get("cvss") is not None else 0,
            1 if item.get("epss") is not None else 0,
            1 if item.get("products") else 0,
            1 if item.get("what_it_means") else 0,
            int(item.get("score") or 0),
            item.get("published_iso") or "",
        )

    items = sorted(items, key=richness, reverse=True)
    kept: list[dict[str, Any]] = []
    seen_urls: dict[str, dict[str, Any]] = {}
    seen_adv: dict[str, dict[str, Any]] = {}
    seen_titles: dict[str, dict[str, Any]] = {}
    seen_cves: dict[str, dict[str, Any]] = {}

    for item in items:
        url_key = item["url"].split("?")[0].rstrip("/").lower()
        title_key = normalize_title_key(item["title"])
        adv_key = item["advisory_id"].upper() if item.get("advisory_id") else ""
        match = None
        if url_key in seen_urls:
            match = seen_urls[url_key]
        elif adv_key and adv_key in seen_adv:
            match = seen_adv[adv_key]
        elif title_key and len(title_key) >= 18 and title_key in seen_titles:
            match = seen_titles[title_key]
        elif item.get("kind") == "story":
            for cve in item.get("cves") or []:
                if cve in seen_cves and seen_cves[cve].get("kind") == "story":
                    match = seen_cves[cve]
                    break

        if match is not None:
            if item["source"] != match["source"] and item["source"] not in match.get("corroborated_by", []):
                match.setdefault("corroborated_by", []).append(item["source"])
            if item.get("is_kev"):
                match["is_kev"] = True
            if item.get("cvss") is not None and (match.get("cvss") is None or item["cvss"] > match["cvss"]):
                match["cvss"] = item["cvss"]
            if "news.google.com" in match.get("url", "") and "news.google.com" not in item.get("url", ""):
                match["url"] = item["url"]
            for cve in item.get("cves", []):
                if cve not in match.setdefault("cves", []) and len(match["cves"]) < 8:
                    match["cves"].append(cve)
            continue

        kept.append(item)
        seen_urls[url_key] = item
        if adv_key:
            seen_adv[adv_key] = item
        if title_key and len(title_key) >= 18:
            seen_titles[title_key] = item
        for cve in item.get("cves") or []:
            seen_cves.setdefault(cve, item)
    return kept


def enrich_nvd_and_epss(items: list[dict[str, Any]]) -> None:
    missing = []
    all_cves: list[str] = []
    for item in items:
        for cve in item.get("cves") or []:
            if cve not in all_cves:
                all_cves.append(cve)
        if item.get("kind") == "advisory" and item.get("cvss") is None:
            for cve in item.get("cves") or []:
                if cve not in missing:
                    missing.append(cve)

    nvd_headers = {}
    api_key = os.environ.get("NVD_API_KEY")
    if api_key:
        nvd_headers["apiKey"] = api_key
    cvss_map: dict[str, float] = {}
    for cve in missing[:NVD_LOOKUP_CAP]:
        try:
            raw = http_get(
                f"https://services.nvd.nist.gov/rest/json/cves/2.0?cveId={cve}",
                extra_headers=nvd_headers or None,
                timeout=14,
                retries=2,
            )
            payload = json.loads(raw.decode("utf-8"))
            vulns = payload.get("vulnerabilities") or []
            if not vulns:
                continue
            metrics = (vulns[0].get("cve") or {}).get("metrics") or {}
            score = None
            for key in ("cvssMetricV31", "cvssMetricV40", "cvssMetricV30", "cvssMetricV2"):
                rows = metrics.get(key) or []
                if rows:
                    score = ((rows[0].get("cvssData") or {}).get("baseScore"))
                    if score is not None:
                        break
            if score is not None:
                cvss_map[cve] = float(score)
        except Exception:
            pass
        time.sleep(0.35 if api_key else 0.7)

    epss_map: dict[str, tuple[float, float]] = {}
    for i in range(0, len(all_cves), 40):
        batch = all_cves[i:i + 40]
        if not batch:
            continue
        try:
            raw = http_get(
                "https://api.first.org/data/v1/epss?cve=" + ",".join(batch),
                extra_headers={"Accept": "application/json"},
                timeout=16,
                retries=2,
            )
            payload = json.loads(raw.decode("utf-8"))
            for row in payload.get("data") or []:
                epss_map[str(row.get("cve", "")).upper()] = (
                    float(row.get("epss") or 0),
                    float(row.get("percentile") or 0),
                )
        except Exception as exc:
            print(f"  EPSS lookup failed: {exc}", flush=True)

    for item in items:
        if item.get("cvss") is None:
            scores = [cvss_map[c] for c in item.get("cves") or [] if c in cvss_map]
            if scores:
                item["cvss"] = max(scores)
                if item["cvss"] >= 9 and item.get("severity") != "critical":
                    item["severity"] = "critical"
                elif item["cvss"] >= 7 and item.get("severity") in ("elevated", "info"):
                    item["severity"] = "high"
        epss_vals = [epss_map[c] for c in item.get("cves") or [] if c in epss_map]
        if epss_vals:
            best = max(epss_vals, key=lambda pair: pair[0])
            item["epss"] = round(best[0], 4)
            item["epss_percentile"] = round(best[1], 4)
            if best[0] >= 0.4:
                item["score"] = min(100, int(item.get("score") or 0) + 6)


# ---------------------------------------------------------------------------
# Daily window, threat meter, payloads
# ---------------------------------------------------------------------------

def previous_brief_date(today_ct: str, archive_dates: list[str]) -> str:
    today = datetime.strptime(today_ct, "%Y-%m-%d")
    prior = [d for d in archive_dates if d < today_ct]
    if prior:
        return max(prior)
    # Monday looks back to Friday when no archive exists yet.
    delta = 3 if today.weekday() == 0 else 1
    return (today - timedelta(days=delta)).strftime("%Y-%m-%d")


def in_daily_window(item: dict[str, Any], prev_date: str, today_ct: str) -> bool:
    seen = item.get("first_seen_date_ct") or item.get("published_date_ct") or ""
    published = item.get("published_date_ct") or ""
    updated = (item.get("updated_iso") or "")[:10]
    if seen and seen > prev_date:
        return True
    if published and prev_date < published <= today_ct:
        return True
    if item.get("advisory_status") == "updated" and updated and prev_date < updated <= today_ct:
        return True
    return False


def threat_meter(items: list[dict[str, Any]], ref_now: datetime) -> dict[str, Any]:
    window = []
    for item in items:
        age = item.get("age_hours")
        if age is None:
            published = parse_date(item.get("published_iso"))
            age = ((ref_now - published).total_seconds() / 3600.0) if published else 999
        if age <= 72:
            window.append(item)

    drivers: list[dict[str, Any]] = []
    score = 16.0
    for item in window:
        age = float(item.get("age_hours") or 0)
        weight = 1.0 if age <= 24 else 0.72 if age <= 48 else 0.45
        contrib = 0.0
        reason = ""
        if item.get("is_kev") and item.get("ot_class") == "core_ot":
            contrib = 16 * weight
            reason = "Exploited OT vulnerability"
        elif item.get("is_kev") and item.get("ot_class") == "boundary":
            contrib = 11 * weight
            reason = "Exploited IT/OT boundary vulnerability"
        elif item.get("category") == "incidents" and item.get("ot_class") != "it":
            contrib = 14 * weight
            reason = "OT or critical-infrastructure incident"
        elif item.get("kind") == "advisory" and item.get("severity") == "critical":
            contrib = 8 * weight
            reason = "Critical ICS advisory"
        elif item.get("severity") == "high" and item.get("ot_class") != "it":
            contrib = 4 * weight
            reason = "High-severity OT item"
        if contrib:
            score += contrib
            drivers.append({
                "title": item.get("title"),
                "reason": reason,
                "contribution": round(contrib, 1),
                "url": item.get("url"),
                "severity": item.get("severity"),
            })
    drivers.sort(key=lambda d: d["contribution"], reverse=True)
    index = int(max(12, min(96, round(score))))
    if index >= 78:
        level = "CRITICAL"
    elif index >= 58:
        level = "HIGH"
    elif index >= 38:
        level = "ELEVATED"
    else:
        level = "GUARDED"
    return {
        "threat_index": index,
        "threat_level": level,
        "window_hours": 72,
        "item_count": len(window),
        "drivers": drivers[:5],
    }


def _build_velocity(items: list[dict[str, Any]], anchor_date_str: str, days: int = 14) -> list[dict[str, Any]]:
    anchor = datetime.strptime(anchor_date_str, "%Y-%m-%d")
    day_keys = [(anchor - timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(days - 1, -1, -1)]
    vmap = {
        key: {"date": key, "label": datetime.strptime(key, "%Y-%m-%d").strftime("%b %d").replace(" 0", " "),
              "stories": 0, "advisories": 0, "total": 0, "critical_high": 0}
        for key in day_keys
    }
    for item in items:
        key = item.get("published_date_ct", "")
        if key in vmap:
            vmap[key]["total"] += 1
            if item.get("kind") == "story":
                vmap[key]["stories"] += 1
            else:
                vmap[key]["advisories"] += 1
            if item.get("severity") in ("critical", "high"):
                vmap[key]["critical_high"] += 1
    return [vmap[key] for key in day_keys]


def summarize_counts(items: list[dict[str, Any]]) -> dict[str, Any]:
    purdue_order = ["L4/5", "L3.5", "L3", "L2", "L1", "L0", "Unknown"]
    purdue_counts = {lvl: {"level": lvl, "count": 0, "critical": 0, "high": 0} for lvl in purdue_order}
    sector_counter: dict[str, int] = {}
    proto_counter: dict[str, int] = {}
    mitre_counter: dict[str, int] = {}
    vendor_counter: dict[str, int] = {}
    category_counter: dict[str, int] = {}
    for item in items:
        category_counter[item["category"]] = category_counter.get(item["category"], 0) + 1
        for lvl in item.get("purdue_levels", []):
            if lvl in purdue_counts:
                purdue_counts[lvl]["count"] += 1
                if item["severity"] == "critical":
                    purdue_counts[lvl]["critical"] += 1
                elif item["severity"] == "high":
                    purdue_counts[lvl]["high"] += 1
        for sec in item.get("sectors", []):
            sector_counter[sec] = sector_counter.get(sec, 0) + 1
        for proto in item.get("protocols", []):
            proto_counter[proto] = proto_counter.get(proto, 0) + 1
        for tactic in item.get("mitre_ics_tactics", []):
            mitre_counter[tactic] = mitre_counter.get(tactic, 0) + 1
        for vendor in item.get("vendors", []):
            vendor_counter[vendor] = vendor_counter.get(vendor, 0) + 1
    return {
        "purdue_counts": [purdue_counts[lvl] for lvl in purdue_order if purdue_counts[lvl]["count"] or lvl != "Unknown"],
        "sector_counts": sorted([{"name": k, "count": v} for k, v in sector_counter.items()], key=lambda x: x["count"], reverse=True),
        "protocol_counts": sorted([{"name": k, "count": v} for k, v in proto_counter.items()], key=lambda x: x["count"], reverse=True)[:8],
        "mitre_counts": sorted([{"name": k, "count": v} for k, v in mitre_counter.items()], key=lambda x: x["count"], reverse=True)[:8],
        "category_counts": category_counter,
        "vendors": [k for k, _ in sorted(vendor_counter.items(), key=lambda x: x[1], reverse=True)][:25],
    }


def build_daily_payload(
    daily_items: list[dict[str, Any]],
    meter_pool: list[dict[str, Any]],
    source_health: list[dict[str, Any]],
    ref_now: datetime,
    today_ct: str,
    prev_date: str,
    previous_threat: int | None,
    velocity_pool: list[dict[str, Any]],
    stale_data: bool,
) -> dict[str, Any]:
    local_now, tz_abbr = to_central(ref_now)
    stories = sorted([i for i in daily_items if i.get("kind") == "story" and i.get("ot_class") != "it"], key=rank_key, reverse=True)
    advisories = sorted([i for i in daily_items if i.get("kind") == "advisory" and i.get("ot_class") != "it"], key=rank_key, reverse=True)
    it_items = sorted([i for i in daily_items if i.get("ot_class") == "it"], key=rank_key, reverse=True)
    core_ot = [i for i in daily_items if i.get("ot_class") == "core_ot"]
    boundary = [i for i in daily_items if i.get("ot_class") == "boundary"]
    top_stories = stories[:5]
    priority_advisories = advisories[:5]
    meter = threat_meter(meter_pool, ref_now)
    delta = None if previous_threat is None else meter["threat_index"] - previous_threat
    quiet = not top_stories and not priority_advisories
    online = [h for h in source_health if h["status"] == "ok"]
    stale_feeds = [h["name"] for h in source_health if h.get("stale")]

    if quiet:
        headline = "Quiet day: no new core OT stories or priority advisories since the previous brief."
        summary = f"Nothing new for the OT watch since {prev_date}. Older items remain in the archive and search."
    else:
        lead = (top_stories[0]["title"] if top_stories else priority_advisories[0]["title"])
        headline = lead
        summary = (
            f"{len(stories)} new OT stor{'y' if len(stories) == 1 else 'ies'} and "
            f"{len(advisories)} advisor{'y' if len(advisories) == 1 else 'ies'} since {prev_date}."
        )

    takeaways = []
    for item in top_stories[:3]:
        takeaways.append(f"{item['title']} — {item.get('what_it_means')}")
    for item in priority_advisories[:2]:
        takeaways.append(f"{item['title']} — {item.get('what_it_means')}")
    if not takeaways:
        takeaways = [summary]

    counts = summarize_counts(stories + advisories)
    kev_hits = [i for i in daily_items if i.get("is_kev")]
    return {
        "schema_version": "3.0",
        "is_rolling_latest": True,
        "is_daily_brief": True,
        "brief_date_ct": today_ct,
        "previous_brief_date_ct": prev_date,
        "latest_story_date_ct": max((i.get("published_date_ct") or today_ct for i in daily_items), default=today_ct),
        "generated_at_iso": iso_z(ref_now),
        "generated_at_ct": format_ct(ref_now),
        "timezone": f"America/Chicago ({tz_abbr})",
        "threat_level": meter["threat_level"],
        "threat_index": meter["threat_index"],
        "threat_delta": delta,
        "threat_drivers": meter["drivers"],
        "threat_window_hours": 72,
        "quiet_day": quiet,
        "stale_data": stale_data,
        "headline": headline,
        "summary": summary,
        "takeaways": takeaways,
        "stats": {
            "total_signals": len(daily_items),
            "story_count": len(stories),
            "advisories_count": len(advisories),
            "it_count": len(it_items),
            "core_ot_count": len(core_ot),
            "boundary_count": len(boundary),
            "kev_count": len(kev_hits),
            "critical_count": sum(1 for i in daily_items if i.get("severity") == "critical"),
            "high_count": sum(1 for i in daily_items if i.get("severity") == "high"),
            "sources_online": len(online),
            "sources_total": len(source_health),
            "sources_stale": len(stale_feeds),
            "unique_cves": len({c for i in daily_items for c in i.get("cves", [])}),
        },
        "velocity_14d": _build_velocity(velocity_pool, local_now.strftime("%Y-%m-%d"), days=14),
        "source_health": sorted(source_health, key=lambda h: (h["status"] != "ok", h.get("stale", False), -h["ot_count"], h["name"])),
        "stories": stories,
        "advisories": advisories,
        "top_stories": top_stories,
        "priority_advisories": priority_advisories,
        "it_items": it_items[:12],
        "core_ot_items": core_ot,
        "boundary_items": boundary,
        **counts,
    }


def build_archive_payload(
    day_items: list[dict[str, Any]],
    source_health: list[dict[str, Any]],
    ref_now: datetime,
    edition_date: str,
    velocity_pool: list[dict[str, Any]],
) -> dict[str, Any]:
    stories = sorted([i for i in day_items if i.get("kind") == "story"], key=rank_key, reverse=True)
    advisories = sorted([i for i in day_items if i.get("kind") == "advisory"], key=rank_key, reverse=True)
    meter = threat_meter(day_items, ref_now)
    counts = summarize_counts(day_items)
    label = datetime.strptime(edition_date, "%Y-%m-%d").strftime("%b %d, %Y").replace(" 0", " ")
    top = stories[0] if stories else (advisories[0] if advisories else None)
    return {
        "schema_version": "3.0",
        "is_rolling_latest": False,
        "is_daily_brief": False,
        "brief_date_ct": edition_date,
        "generated_at_iso": iso_z(ref_now),
        "generated_at_ct": format_ct(ref_now),
        "threat_level": meter["threat_level"],
        "threat_index": meter["threat_index"],
        "threat_delta": None,
        "threat_drivers": meter["drivers"],
        "headline": f"{label}: {len(stories)} stor{'y' if len(stories) == 1 else 'ies'} and {len(advisories)} advisor{'y' if len(advisories) == 1 else 'ies'}.",
        "summary": top["title"] if top else f"No items archived for {label}.",
        "takeaways": [top["title"] + " — " + top.get("what_it_means", "")] if top else [f"No archived headlines for {label}."],
        "stats": {
            "total_signals": len(day_items),
            "story_count": len(stories),
            "advisories_count": len(advisories),
            "kev_count": sum(1 for i in day_items if i.get("is_kev")),
            "critical_count": sum(1 for i in day_items if i.get("severity") == "critical"),
            "high_count": sum(1 for i in day_items if i.get("severity") == "high"),
            "sources_online": sum(1 for h in source_health if h["status"] == "ok"),
            "sources_total": len(source_health),
            "unique_cves": len({c for i in day_items for c in i.get("cves", [])}),
        },
        "velocity_14d": _build_velocity(velocity_pool, edition_date, days=14),
        "source_health": source_health,
        "stories": stories,
        "advisories": advisories,
        "top_stories": stories[:5],
        "priority_advisories": advisories[:5],
        "it_items": [i for i in day_items if i.get("ot_class") == "it"],
        **counts,
    }


def render_markdown(payload: dict[str, Any]) -> str:
    stats = payload["stats"]
    lines = [
        f"# MT-Lab OT Daily Brief ({payload['brief_date_ct']})",
        "",
        f"Generated: {payload['generated_at_ct']} | Threat: **{payload['threat_level']} ({payload['threat_index']}/100)**",
        "",
        f"> {payload['headline']}",
        "",
        payload.get("summary") or "",
        "",
        "## What matters today",
    ]
    for item in payload.get("top_stories") or payload.get("stories", [])[:5]:
        lines.append(f"- **[{item['title']}]({item['url']})** ({item['source']}, {item.get('severity')})")
        lines.append(f"  {item.get('what_it_means') or item.get('summary')}")
    lines.extend(["", "## Priority advisories"])
    for item in payload.get("priority_advisories") or payload.get("advisories", [])[:5]:
        cvss = f"{item['cvss']:.1f}" if item.get("cvss") is not None else "N/A"
        lines.append(f"- **[{item['title']}]({item['url']})** CVSS {cvss}{' | KEV' if item.get('is_kev') else ''}")
        lines.append(f"  {item.get('what_it_means') or item.get('summary')}")
    lines.extend([
        "",
        "## Snapshot",
        f"- Stories: **{stats['story_count']}**",
        f"- Advisories: **{stats['advisories_count']}** ({stats.get('unique_cves', 0)} CVEs, **{stats['kev_count']}** KEV)",
        f"- Feeds: **{stats['sources_online']}/{stats['sources_total']}** online",
        "",
    ])
    return "\n".join(lines)


def render_email_html(payload: dict[str, Any]) -> str:
    def esc(value: Any) -> str:
        return html.escape(str(value or ""), quote=True)

    delta = payload.get("threat_delta")
    if delta is None:
        delta_txt = "No prior meter"
    elif delta > 0:
        delta_txt = f"Up {delta} from yesterday"
    elif delta < 0:
        delta_txt = f"Down {abs(delta)} from yesterday"
    else:
        delta_txt = "Unchanged from yesterday"

    rows = []
    for item in (payload.get("top_stories") or [])[:5]:
        rows.append(
            "<tr>"
            f"<td style='padding:10px 0;border-bottom:1px solid #2a2418;color:#f4efe4;font-family:Arial,sans-serif;font-size:15px;line-height:1.4;'>"
            f"<a href='{esc(item['url'])}' style='color:#d4af37;text-decoration:none;font-weight:bold;'>{esc(item['title'])}</a><br>"
            f"<span style='color:#c8bfae;font-size:13px;'>{esc(item.get('source'))} · {esc(item.get('severity'))}</span><br>"
            f"<span style='color:#efe7d6;font-size:13px;'>{esc(item.get('what_it_means'))}</span>"
            "</td></tr>"
        )
    adv_rows = []
    for item in (payload.get("priority_advisories") or [])[:5]:
        cvss = f"{item['cvss']:.1f}" if item.get("cvss") is not None else "N/A"
        adv_rows.append(
            "<tr>"
            f"<td style='padding:8px 0;border-bottom:1px solid #2a2418;color:#f4efe4;font-family:Arial,sans-serif;font-size:14px;'>"
            f"<a href='{esc(item['url'])}' style='color:#d4af37;text-decoration:none;'>{esc(item['title'])}</a><br>"
            f"<span style='color:#c8bfae;font-size:12px;'>CVSS {esc(cvss)}"
            f"{' · KEV' if item.get('is_kev') else ''}"
            f"{' · ' + esc(', '.join(item.get('vendors') or []))} </span><br>"
            f"<span style='color:#efe7d6;font-size:13px;'>{esc(item.get('what_it_means'))}</span>"
            "</td></tr>"
        )
    driver_txt = "; ".join(d.get("reason", "") for d in (payload.get("threat_drivers") or [])[:3]) or "No high-weight drivers in the last 72 hours."
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>MT-Lab OT Daily Brief {esc(payload.get('brief_date_ct'))}</title>
</head>
<body style="margin:0;padding:0;background:#0b0d10;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#0b0d10;">
    <tr>
      <td align="center" style="padding:20px 10px;">
        <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:600px;max-width:600px;background:#14110c;border:1px solid #3a3120;">
          <tr>
            <td style="padding:22px 24px 8px;font-family:Arial,sans-serif;color:#d4af37;font-size:12px;letter-spacing:1px;">MT-LAB OT DAILY BRIEF</td>
          </tr>
          <tr>
            <td style="padding:0 24px 8px;font-family:Arial,sans-serif;color:#f7f1e4;font-size:24px;font-weight:bold;">{esc(payload.get('brief_date_ct'))}</td>
          </tr>
          <tr>
            <td style="padding:0 24px 16px;font-family:Arial,sans-serif;color:#c8bfae;font-size:13px;">Generated {esc(payload.get('generated_at_ct'))}</td>
          </tr>
          <tr>
            <td style="padding:0 24px 16px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#1c1810;border:1px solid #3a3120;">
                <tr>
                  <td style="padding:14px 16px;font-family:Arial,sans-serif;color:#f7f1e4;font-size:16px;">
                    Threat {esc(payload.get('threat_level'))} · {esc(payload.get('threat_index'))}/100<br>
                    <span style="color:#d4af37;font-size:13px;">{esc(delta_txt)}</span><br>
                    <span style="color:#c8bfae;font-size:13px;">{esc(driver_txt)}</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:0 24px 8px;font-family:Arial,sans-serif;color:#f7f1e4;font-size:16px;">{esc(payload.get('headline'))}</td>
          </tr>
          <tr>
            <td style="padding:8px 24px 4px;font-family:Arial,sans-serif;color:#d4af37;font-size:13px;font-weight:bold;">TOP STORIES</td>
          </tr>
          <tr><td style="padding:0 24px 12px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{''.join(rows) or '<tr><td style="color:#c8bfae;font-family:Arial,sans-serif;font-size:13px;">No new OT stories since the previous brief.</td></tr>'}</table></td></tr>
          <tr>
            <td style="padding:8px 24px 4px;font-family:Arial,sans-serif;color:#d4af37;font-size:13px;font-weight:bold;">PRIORITY ADVISORIES</td>
          </tr>
          <tr><td style="padding:0 24px 18px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{''.join(adv_rows) or '<tr><td style="color:#c8bfae;font-family:Arial,sans-serif;font-size:13px;">No new priority advisories since the previous brief.</td></tr>'}</table></td></tr>
          <tr>
            <td style="padding:12px 24px 20px;font-family:Arial,sans-serif;color:#8d8474;font-size:12px;">
              Full brief: https://mthompson6782.github.io/MT-Lab/ot-daily-brief/?date={esc(payload.get('brief_date_ct'))}
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


def compact_search_entry(item: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "id", "kind", "title", "summary", "url", "source", "pillar", "category", "severity",
        "score", "read_minutes", "published_date_ct", "published_ct_short", "published_iso",
        "advisory_id", "cves", "cvss", "epss", "is_kev", "vendors", "products", "protocols",
        "sectors", "purdue_levels", "mitre_ics_tactics", "corroborated_by", "ot_class",
        "what_it_means", "advisory_status", "first_published_ct", "updated_ct", "fixed_versions",
    ]
    return {key: item.get(key) for key in keys}


def load_existing_archive_items(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        out: list[dict[str, Any]] = []
        for bucket in ("stories", "advisories", "it_items"):
            for item in old.get(bucket) or []:
                if "kind" not in item:
                    item["kind"] = "advisory" if item.get("source_id") in ADVISORY_SOURCE_IDS else "story"
                item.setdefault("ot_class", "core_ot" if item.get("kind") == "advisory" else "core_ot")
                item.setdefault("what_it_means", "")
                out.append(item)
        return out
    except Exception:
        return []


def archive_ids(path: Path) -> set[str]:
    return {item.get("id") for item in load_existing_archive_items(path) if item.get("id")}


def write_json(path: Path, payload: Any, indent: int | None = 2) -> None:
    path.write_text(json.dumps(payload, indent=indent, ensure_ascii=False), encoding="utf-8")


def collection_ok(health: list[dict[str, Any]], item_count: int) -> tuple[bool, str]:
    total = len(health) or 1
    online = sum(1 for h in health if h["status"] == "ok")
    cisa = next((h for h in health if h["id"] == "cisa-ics-rss"), None)
    if cisa is None or cisa["status"] != "ok":
        return False, "CISA ICS advisory collection failed"
    if online / total < 0.60:
        return False, f"Only {online}/{total} sources succeeded"
    if item_count < 10:
        return False, f"Only {item_count} items survived filtering"
    return True, ""


def main() -> int:
    t_start = time.monotonic()
    ref_now = now_utc()
    today_ct = to_central(ref_now)[0].strftime("%Y-%m-%d")
    print(f"[OT Daily Brief v3] Collecting for {today_ct}", flush=True)

    cfg = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    sources = cfg["sources"]
    parallel_sources = [s for s in sources if not s.get("google_news")]
    gn_sources = [s for s in sources if s.get("google_news")]

    source_health: list[dict[str, Any]] = []
    raw_items: list[dict[str, Any]] = []
    kev_cve_set: set[str] = set()

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [pool.submit(fetch_source, source) for source in parallel_sources]
        for fut in concurrent.futures.as_completed(futures):
            health, items, kev_set = fut.result()
            source_health.append(health)
            raw_items.extend(items)
            kev_cve_set.update(kev_set)
            print(f"  fetched {health['name']}: {health['status']} raw={health['raw_count']}", flush=True)

    for idx, source in enumerate(gn_sources):
        if idx > 0:
            time.sleep(0.75)
        health, items, kev_set = fetch_source(source)
        source_health.append(health)
        raw_items.extend(items)
        kev_cve_set.update(kev_set)
        print(f"  fetched {health['name']}: {health['status']} raw={health['raw_count']}", flush=True)

    # Prefer direct publisher URLs over Google News redirects.
    gn_items = [item for item in raw_items if "news.google.com" in (item.get("url") or "")]
    if gn_items:
        print(f"  resolving {len(gn_items)} Google News links", flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            resolved = list(pool.map(lambda it: resolve_direct_url(it["url"]), gn_items))
        for item, url in zip(gn_items, resolved):
            item["url"] = url

    health_by_id = {h["id"]: h for h in source_health}
    enriched: list[dict[str, Any]] = []
    for raw in raw_items:
        item = enrich_and_filter(raw, kev_cve_set, ref_now)
        if item is not None:
            enriched.append(item)
            if item["source_id"] in health_by_id:
                health_by_id[item["source_id"]]["ot_count"] += 1

    ok, reason = collection_ok(source_health, len(enriched))
    if not ok:
        print(f"[OT Daily Brief] FAIL-SAFE: {reason}. Existing latest edition was left unchanged.", file=sys.stderr, flush=True)
        for health in source_health:
            if health["status"] != "ok":
                print(f"  ERROR {health['name']}: {health['error']}", file=sys.stderr)
        return 2

    enrich_nvd_and_epss(enriched)
    deduped_all = deduplicate(enriched)
    print(f"  enriched {len(enriched)} items; EPSS filled on {sum(1 for i in enriched if i.get('epss') is not None)}", flush=True)

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    existing_first_seen: dict[str, str] = {}
    existing_keys: set[str] = set()
    by_date: dict[str, list[dict[str, Any]]] = {}
    archive_dates = []
    for arch_path in ARCHIVE_DIR.glob("*.json"):
        day = arch_path.stem
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", day):
            continue
        archive_dates.append(day)
        for item in load_existing_archive_items(arch_path):
            if SPAM_DOMAIN_RE.search(f"{item.get('source', '')} {item.get('url', '')}") or SPAM_TITLE_RE.search(item.get("title", "")):
                continue
            if item.get("is_kev") or item.get("source_id") == "cisa-kev":
                blob = f"{item.get('title', '')} {item.get('summary', '')} {' '.join(item.get('vendors') or [])} {' '.join(item.get('products') or [])}"
                if classify_kev_bucket("", "", item.get("title", ""), blob) is None:
                    continue
            text = tagging_text(item.get("title", ""), item.get("summary", ""))
            item["mitre_ics_tactics"] = match_dict(MITRE_ICS_RULES, text)[:4]
            item["mitre_inferred"] = bool(item["mitre_ics_tactics"])
            if not item.get("purdue_levels") or item.get("purdue_levels") == ["L1", "L2"] or item.get("purdue_levels") == ["L3", "L4/5"]:
                guessed = match_dict(PURDUE_RULES, text)
                item["purdue_levels"] = guessed or ["Unknown"]
                item["purdue_inferred"] = not bool(guessed)
            item.setdefault("ot_class", classify_ot_class(item, text, item.get("kind") or "story"))
            item.setdefault("what_it_means", what_it_means(item))
            if item.get("kind") != "advisory":
                has_ot = bool(OT_STRONG_RE.search(text) or CORE_ICS_RE.search(text))
                has_boundary = bool(BOUNDARY_STORY_RE.search(text))
                if not (has_ot or (has_boundary and STORY_CYBER_RE.search(text))):
                    continue
            keys = [item.get("id") or "", (item.get("url") or "").split("?")[0].rstrip("/").lower(), (item.get("advisory_id") or "").upper()]
            for key in keys:
                if key:
                    existing_keys.add(key)
                    if item.get("first_seen_date_ct"):
                        existing_first_seen[key] = item["first_seen_date_ct"]
            item_date = item.get("published_date_ct") or day
            by_date.setdefault(item_date, []).append(item)

    for item in deduped_all:
        keys = [item.get("id") or "", (item.get("url") or "").split("?")[0].rstrip("/").lower(), (item.get("advisory_id") or "").upper()]
        seen = next((existing_first_seen[k] for k in keys if k and k in existing_first_seen), None)
        if seen:
            item["first_seen_date_ct"] = seen
        elif any(k and k in existing_keys for k in keys):
            # Already archived before first-seen tracking existed: do not treat as new today.
            item["first_seen_date_ct"] = item.get("published_date_ct") or today_ct
        else:
            item["first_seen_date_ct"] = today_ct
        by_date.setdefault(item["published_date_ct"], []).append(item)

    all_archive_items: list[dict[str, Any]] = []
    for day in sorted(by_date.keys()):
        day_items = deduplicate(by_date[day])
        by_date[day] = day_items
        all_archive_items.extend(day_items)
    all_archive_items = deduplicate(all_archive_items)
    enrich_nvd_and_epss(all_archive_items)

    prev_date = previous_brief_date(today_ct, archive_dates)
    previous_threat = None
    prev_path = ARCHIVE_DIR / f"{prev_date}.json"
    if prev_path.exists():
        try:
            prev_payload = json.loads(prev_path.read_text(encoding="utf-8"))
            if str(prev_payload.get("schema_version") or "").startswith("3"):
                previous_threat = prev_payload.get("threat_index")
        except Exception:
            previous_threat = None
    latest_path = DATA_DIR / "latest.json"
    if previous_threat is None and latest_path.exists():
        try:
            prev_latest = json.loads(latest_path.read_text(encoding="utf-8"))
            if str(prev_latest.get("schema_version") or "").startswith("3"):
                previous_threat = prev_latest.get("threat_index")
        except Exception:
            previous_threat = None

    calendar_index: list[dict[str, Any]] = []
    for day in sorted(by_date.keys(), reverse=True):
        day_items = by_date[day]
        if not day_items:
            continue
        day_payload = build_archive_payload(day_items, source_health, ref_now, day, all_archive_items)
        out_path = ARCHIVE_DIR / f"{day}.json"
        new_ids = {i.get("id") for i in day_items}
        if not out_path.exists() or archive_ids(out_path) != new_ids:
            write_json(out_path, day_payload)
        top_item = (day_payload["stories"] or day_payload["advisories"] or [None])[0]
        calendar_index.append({
            "date": day,
            "story_count": day_payload["stats"]["story_count"],
            "advisory_count": day_payload["stats"]["advisories_count"],
            "total_count": day_payload["stats"]["total_signals"],
            "critical_count": day_payload["stats"]["critical_count"],
            "kev_count": day_payload["stats"]["kev_count"],
            "threat_level": day_payload["threat_level"],
            "threat_index": day_payload["threat_index"],
            "top_story_title": top_item["title"] if top_item else "",
        })

    daily_items = [item for item in all_archive_items if in_daily_window(item, prev_date, today_ct)]
    meter_pool = []
    for item in all_archive_items:
        published = parse_date(item.get("published_iso"))
        if published and (ref_now - published).total_seconds() <= 72 * 3600:
            item = dict(item)
            item["age_hours"] = round((ref_now - published).total_seconds() / 3600.0, 1)
            meter_pool.append(item)

    newest_generated = None
    if latest_path.exists():
        try:
            newest_generated = parse_date(json.loads(latest_path.read_text(encoding="utf-8")).get("generated_at_iso"))
        except Exception:
            newest_generated = None
    stale_data = bool(newest_generated and (ref_now - newest_generated).total_seconds() > 36 * 3600)

    latest_payload = build_daily_payload(
        daily_items,
        meter_pool,
        source_health,
        ref_now,
        today_ct,
        prev_date,
        previous_threat if isinstance(previous_threat, int) else None,
        all_archive_items,
        stale_data,
    )

    search_index = [compact_search_entry(item) for item in all_archive_items]
    write_json(DATA_DIR / "latest.json", latest_payload)
    write_json(DATA_DIR / "calendar-index.json", calendar_index)
    # Keep index.json as a compatibility alias, but it is no longer a second source of truth.
    write_json(DATA_DIR / "index.json", calendar_index)
    (DATA_DIR / "search-index.json").write_text(json.dumps(search_index, ensure_ascii=False), encoding="utf-8")
    (DATA_DIR / "brief-latest.md").write_text(render_markdown(latest_payload), encoding="utf-8")
    (DATA_DIR / "email-latest.html").write_text(render_email_html(latest_payload), encoding="utf-8")

    js_bundle = (
        "window.__OT_BRIEF_DATA__ = "
        + json.dumps(latest_payload, ensure_ascii=False)
        + ";\nwindow.__OT_CALENDAR_INDEX__ = "
        + json.dumps(calendar_index, ensure_ascii=False)
        + ";\n"
    )
    (DATA_DIR / "latest.js").write_text(js_bundle, encoding="utf-8")

    elapsed = time.monotonic() - t_start
    stats = latest_payload["stats"]
    print(f"[OT Daily Brief v3] Date: {today_ct} | Generated: {latest_payload['generated_at_ct']} | Elapsed: {elapsed:.1f}s")
    print(f"[OT Daily Brief v3] Sources online: {stats['sources_online']}/{stats['sources_total']} | Daily stories: {stats['story_count']} | Daily advisories: {stats['advisories_count']} | Threat: {latest_payload['threat_level']} ({latest_payload['threat_index']}/100)")
    print(f"[OT Daily Brief v3] Window since {prev_date} | Quiet: {latest_payload['quiet_day']} | Archive dates: {len(calendar_index)} | Search: {len(search_index)}")
    print("\n--- Feed Health ---")
    for health in latest_payload["source_health"]:
        stale = " STALE" if health.get("stale") else ""
        err = f" ({health['error']})" if health["error"] else ""
        newest = health.get("newest_item_ct") or "n/a"
        print(f"  {health['status'].upper():5s} | {health['name'][:34]:34s} | OT:{health['ot_count']:2d} / Raw:{health['raw_count']:2d} | newest {newest}{stale}{err}")
    print("\n--- Top stories ---")
    for idx, item in enumerate(latest_payload.get("top_stories") or [], 1):
        print(f"  {idx}. [{item['score']:3d}|{item['ot_class']:8s}] {item['title'][:88]}")
    print("\n--- Priority advisories ---")
    for idx, item in enumerate(latest_payload.get("priority_advisories") or [], 1):
        print(f"  {idx}. [{item.get('cvss')}|KEV={item.get('is_kev')}] {item['title'][:88]}")
    cisa_count = sum(1 for item in all_archive_items if str(item.get("advisory_id", "")).startswith("ICS"))
    print(f"\nCISA ICS/ICSMA advisories in archive pool: {cisa_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
