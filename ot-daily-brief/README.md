# MT-Lab OT Daily Brief

News-first daily Operational Technology (OT) and Industrial Control Systems (ICS) cybersecurity story aggregator built for `MT-Lab`, with cross-archive instant search and an interactive historical calendar.

## What It Tracks (27 Live-Verified Sources)

- **Dedicated OT/ICS Press:** Industrial Cyber, SecurityWeek ICS/OT
- **Critical Infrastructure & Security Journalism:** BleepingComputer OT & Infra, Help Net Security, Infosecurity Magazine, Cybersecurity Dive, The Record, Dark Reading, CyberScoop, The Hacker News
- **Threat Research Labs:** OT Research Labs Watch (Dragos, Nozomi, TXOne, Forescout, Armis), Kaspersky ICS CERT, Waterfall Security, Google Threat Intelligence (Mandiant), Palo Alto Unit 42, Cisco Talos, Microsoft Security Blog
- **Standards, Policy & Practitioners:** Dale Peterson (ICS Catalyst), OT Cyber Policy & Incidents Wire, SANS Internet Storm Center, NIST Cybersecurity Insights, Utility Dive
- **Official Advisories & KEVs (dedicated watchlist tab):** CISA ICS Advisories (CSAF GitHub feed), CISA KEV Catalog, CERT@VDE RSS, Siemens ProductCERT (CSAF JSON feed), Claroty Team82

## Key Capabilities

- **News-First Brief:** Separates editorial news stories (`kind: "story"`) from raw technical advisories (`kind: "advisory"`) so actual daily OT stories lead the front page while CVEs and KEVs stay organized in their own watchlist.
- **Interactive Archive Calendar:** Monthly calendar right next to the masthead lets you jump back to any prior day's brief with hover headline previews, coverage/severity dots, and `Prev` / `Next` day steppers. Historical `archive/YYYY-MM-DD.json` files merge non-destructively every run.
- **Full Cross-Archive Search:** Press `/` to search across every archived date at once (`All archive`) or scope to the `Selected view`, with highlighted matches (`<mark>`), vendor/severity filters, and instant drawer inspection.
- **Animated Visuals & Graphics:** Compact SVG radial Threat Condition Gauge, interactive Purdue Model (`L4/5` through `L0`) conduit flow topology, clickable 14-day story/advisory velocity spline chart, clickable sector exposure bars, and `Protocols` / `ATT&CK for ICS` matrix toggle.

## Local Run

Zero third-party Python dependencies are required:

```bash
python ot-daily-brief/scripts/build_brief.py
```

Outputs generated under `ot-daily-brief/data/`:
- `latest.json` and `latest.js` (also embeds `calendar-index` and `search-index` for instant offline/`file://` browsing)
- `calendar-index.json` (per-day counts, threat levels, and top headlines for the calendar)
- `search-index.json` (searchable catalog across every archived day)
- `archive/YYYY-MM-DD.json` (merged dated Central Time editions)
- `brief-latest.md` (clean Markdown daily brief leading with top news stories)

## Daily Schedule

- **GitHub Actions:** `.github/workflows/ot-daily-brief.yml` runs daily at `12:30 UTC` (7:30 AM CDT / 6:30 AM CST so the brief is ready by 7:30 AM CT year-round), merges updated daily archives under `ot-daily-brief/data/`, and triggers `.github/workflows/deploy.yml` to redeploy GitHub Pages.
- **Local Antigravity Automation (optional):** Configured for `7:30 AM CT` (`America/Chicago`), created disabled until enabled in the Automations dashboard.
