#!/usr/bin/env python3
"""Optimize OT with MT comic strips and generate comics.json / comics.js manifests.

Usage:
    python ot-daily-brief/scripts/build_comics_manifest.py [raw_source_dir]

Expects files matching OT_with_MT_NN_*.jpg (01..99) and optionally
OT_with_MT_Character_Cast.jpg. Explicitly ignores reference photos, backups,
PDFs, and ZIP archives.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from PIL import Image, ImageOps


ROOT_DIR = Path(__file__).resolve().parent.parent
COMICS_DIR = ROOT_DIR / "comics"
IMG_DIR = COMICS_DIR / "img"
THUMB_DIR = COMICS_DIR / "thumbs"

TITLE_OVERRIDES = {
    1: "Patch Tuesday",
    2: "Threat Landscape",
    3: "Mandatory Guidance",
    4: "SL4 Everywhere",
    5: "Active Scan at 2 AM",
    6: "Totally Air-Gapped",
    7: "Volkov vs. Isaac Newton",
    8: "CVSS 9.8 vs. $4 Key",
    9: "Zero OT Malware, Zero Boxes",
    10: "Default Credentials",
    11: "Just Install EDR",
    12: "Zombie Purdue Model",
    13: "The $1,200 Mistake",
    14: "The 90-Day Password",
    15: "Who Owns This Beige Box?",
    16: "My Name's In It",
    17: "The MITRE Testbed",
    18: "Micro Reactor, Mega Stakes",
    19: "Death to Dead PDFs",
    20: "Quantum-Proof Cleartext",
    21: "Cyber Pearl Harbor",
    22: "Autonomous AI to the Rescue",
    23: "The Contractor's TeamViewer",
    24: "Next Maintenance Window",
    25: "Dave's Laptop",
    26: "Best Buy Air Gap",
    27: "Zero Trust on 1998 Silicon",
    28: "10,000 Critical Alerts",
    29: "The Brick in the Door",
}

TAG_MAP = {
    1: ["patching", "maintenance", "plc"],
    2: ["threat landscape", "ics", "risk"],
    3: ["standards", "governance", "compliance"],
    4: ["iec 62443", "sl4", "engineering judgment"],
    5: ["scanning", "availability", "outage"],
    6: ["air gap", "usb", "segmentation"],
    7: ["physics", "safety", "control"],
    8: ["cvss", "physical security", "cabinet key"],
    9: ["metrics", "detection", "blind spots"],
    10: ["credentials", "passwords", "legacy"],
    11: ["edr", "it/ot", "endpoints"],
    12: ["purdue model", "architecture", "zones"],
    13: ["budget", "cost", "downtime"],
    14: ["passwords", "identity", "operations"],
    15: ["asset inventory", "ownership", "legacy"],
    16: ["attribution", "ownership", "incident"],
    17: ["mitre", "testbed", "research"],
    18: ["nuclear", "microreactor", "safety"],
    19: ["standards", "oscal", "documentation"],
    20: ["quantum", "pqc", "cleartext", "modbus"],
    21: ["hype", "threat intel", "policy"],
    22: ["ai", "automation", "safety"],
    23: ["vendors", "remote access", "teamviewer"],
    24: ["patching", "maintenance window", "uptime"],
    25: ["laptop", "transient asset", "malware"],
    26: ["air gap", "shadow it", "diy"],
    27: ["zero trust", "legacy silicon", "architecture"],
    28: ["alerts", "soc", "signal-to-noise"],
    29: ["physical security", "door", "human factor"],
}

MAX_FULL_WIDTH = 1600
MAX_THUMB_WIDTH = 560
FULL_QUALITY = 86
THUMB_QUALITY = 82


def optimize_jpeg(src: Path, dst: Path, max_width: int, quality: int) -> tuple[int, int, int]:
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if im.width > max_width:
            ratio = max_width / float(im.width)
            new_h = max(1, int(round(im.height * ratio)))
            im = im.resize((max_width, new_h), Image.Resampling.LANCZOS)
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.save(dst, format="JPEG", quality=quality, optimize=True, progressive=True)
        return im.width, im.height, dst.stat().st_size


def human_title_from_slug(slug: str) -> str:
    return slug.replace("_", " ").strip()


def main() -> int:
    raw_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else COMICS_DIR / "raw"
    if not raw_dir.exists():
        raise SystemExit(f"Raw directory not found: {raw_dir}")

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    THUMB_DIR.mkdir(parents=True, exist_ok=True)

    issues: list[dict[str, object]] = []
    cast_obj: dict[str, object] | None = None
    total_bytes = 0

    pattern = re.compile(r"^OT_with_MT_(\d{2})_(.+)\.(?:jpg|jpeg|png)$", re.I)

    for p in sorted(raw_dir.iterdir()):
        if not p.is_file():
            continue
        name = p.name
        low = name.lower()
        # Safety exclusion: never ingest reference photo or backup cast
        if "reference_michael" in low or "backup" in low:
            print(f"SKIP (excluded): {name}")
            continue

        if low == "ot_with_mt_character_cast.jpg":
            fw, fh, fsz = optimize_jpeg(p, IMG_DIR / "character-cast.jpg", MAX_FULL_WIDTH, FULL_QUALITY)
            _, _, tsz = optimize_jpeg(p, THUMB_DIR / "character-cast.jpg", MAX_THUMB_WIDTH, THUMB_QUALITY)
            total_bytes += fsz + tsz
            cast_obj = {
                "id": "character-cast",
                "title": "OT with MT Character Cast",
                "label": "Character Cast",
                "image": "comics/img/character-cast.jpg",
                "thumb": "comics/thumbs/character-cast.jpg",
                "width": fw,
                "height": fh,
                "tags": ["cast", "characters", "reference"],
            }
            print(f"OK   [CAST] {name:46s} -> {fw}x{fh} ({fsz // 1024}KB + {tsz // 1024}KB thumb)")
            continue

        m = pattern.match(name)
        if not m:
            print(f"SKIP (unmatched): {name}")
            continue

        num = int(m.group(1))
        slug = m.group(2)
        title = TITLE_OVERRIDES.get(num, human_title_from_slug(slug))
        out_name = f"issue-{num:02d}.jpg"
        fw, fh, fsz = optimize_jpeg(p, IMG_DIR / out_name, MAX_FULL_WIDTH, FULL_QUALITY)
        _, _, tsz = optimize_jpeg(p, THUMB_DIR / out_name, MAX_THUMB_WIDTH, THUMB_QUALITY)
        total_bytes += fsz + tsz

        issues.append({
            "issue": num,
            "id": f"issue-{num:02d}",
            "title": title,
            "label": f"Issue #{num:02d}",
            "image": f"comics/img/{out_name}",
            "thumb": f"comics/thumbs/{out_name}",
            "width": fw,
            "height": fh,
            "tags": TAG_MAP.get(num, ["ot cybersecurity", "ics"]),
        })
        print(f"OK   [#{num:02d}] {name:46s} -> {fw}x{fh} ({fsz // 1024}KB + {tsz // 1024}KB thumb)")

    issues.sort(key=lambda x: int(x["issue"]))
    manifest = {
        "series": "OT with MT",
        "count": len(issues),
        "character_cast": cast_obj,
        "issues": issues,
    }

    (COMICS_DIR / "comics.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    (COMICS_DIR / "comics.js").write_text(
        "window.__OT_COMICS__ = " + json.dumps(manifest, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )

    print(f"\n[OT Comics] Processed {len(issues)} issues" + (" + character cast" if cast_obj else ""))
    print(f"[OT Comics] Total optimized size: {total_bytes / (1024 * 1024):.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
