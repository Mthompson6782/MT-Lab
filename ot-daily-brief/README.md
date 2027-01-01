# MT-Lab OT Daily Brief

Daily Operational Technology (OT) and Industrial Control Systems (ICS) cybersecurity brief for the MT-Lab OT team.

## What it collects

- **CISA ICS advisories** from the official ICS and ICS Medical RSS feeds, enriched from CISA CSAF documents (CVSS, products, remediations, first published vs updated).
- **Vendor PSIRT:** Siemens ProductCERT CSAF, CERT@VDE, Cisco, Palo Alto Networks, Fortinet, Kaspersky ICS CERT, Claroty Team82.
- **CISA KEV:** only OT and IT/OT boundary entries. The newest KEVs are no longer included just because they are new.
- **OT press and labs:** Industrial Cyber, SecurityWeek ICS/OT, Waterfall, Dale Peterson, and filtered tier-2 security news.

Rockwell and Schneider Electric public PSIRT pages currently reject automated fetches. Their advisories still arrive through CISA ICS RSS/CSAF when CISA publishes them.

NVD CVSS lookup works without a key. Set optional `NVD_API_KEY` to raise the rate limit. FIRST EPSS needs no key.

## Daily brief

The default page is a true daily brief: items first collected since the previous edition (Monday looks back through the prior archive day). It shows five top stories and five priority advisories, each with a short "what it means for us" line. Older items stay in the archive and search.

The threat meter uses the last 72 hours, lists its drivers, and compares with yesterday.

Items are split into core OT, IT/OT boundary, and optional IT.

## Local run

```bash
python ot-daily-brief/scripts/build_brief.py
```

## OT with MT Comics

Includes all 29 web-optimized `OT with MT` comic strips plus the character cast under `ot-daily-brief/comics/`. The daily spotlight rotates deterministically with the brief's edition date, and the full gallery supports search, keyboard navigation, and shareable `#comic=N` links. To regenerate after adding new issues:

```bash
python ot-daily-brief/scripts/build_comics_manifest.py path/to/raw_comics_folder
```

Outputs under `ot-daily-brief/data/`:

- `latest.json` / `latest.js` — today’s brief and calendar index
- `search-index.json` — loaded on demand by the page
- `archive/YYYY-MM-DD.json` — dated editions; share with `?date=YYYY-MM-DD`
- `brief-latest.md` — Markdown brief
- `email-latest.html` — Outlook-safe inline-CSS email

The collector exits without overwriting `latest` if CISA ICS collection fails, fewer than 60% of sources succeed, or fewer than 10 items survive filtering.

## Schedule

GitHub Actions runs at `12:30 UTC` (6:30 AM CST / 7:30 AM CDT) so the brief is ready by 7:30 AM Central year-round.
