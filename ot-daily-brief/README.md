# MT-Lab OT Daily Brief

Automated daily Operational Technology (OT) and Industrial Control Systems (ICS) cybersecurity intelligence aggregator built for `MT-Lab`.

## What It Tracks (24 Live-Verified Sources)

- **Official Advisories & KEVs:** CISA ICS Advisories (CSAF GitHub feed), CISA KEV Catalog, CERT@VDE RSS, Siemens ProductCERT (CSAF JSON feed)
- **Dedicated OT/ICS Press:** Industrial Cyber, SecurityWeek ICS/OT
- **Threat Research Labs:** Claroty Team82, Kaspersky ICS CERT, Waterfall Security, OT Research Labs Watch (Dragos, Nozomi, TXOne, Forescout, Armis), Google Threat Intelligence (Mandiant), Palo Alto Unit 42, Cisco Talos, Microsoft Security Blog
- **Standards, Policy & Critical Infrastructure:** Dale Peterson (ICS Catalyst), OT Cyber Policy & Incidents Wire, SANS Internet Storm Center, NIST Cybersecurity Insights, Utility Dive, The Record, BleepingComputer, Dark Reading, CyberScoop, The Hacker News

## Local Run

Zero third-party Python dependencies are required:

```bash
python ot-daily-brief/scripts/build_brief.py
```

Outputs generated under `ot-daily-brief/data/`:
- `latest.json` and `latest.js` (used by `index.html` over both HTTP and `file://`)
- `archive/YYYY-MM-DD.json` (dated Central Time snapshots)
- `index.json` (archive selector index)
- `brief-latest.md` (clean Markdown daily briefing)

## Daily Schedule

- **GitHub Actions:** `.github/workflows/ot-daily-brief.yml` runs daily at `12:30 UTC` (7:30 AM CDT / 6:30 AM CST so the brief is ready by 7:30 AM CT year-round), commits updated `ot-daily-brief/data/`, and triggers `.github/workflows/deploy.yml` to redeploy GitHub Pages.
- **Local Antigravity Automation (optional):** Configured at `7:30 AM CT` (`America/Chicago`), created disabled until enabled in the Automations dashboard.

## Visual Features

- Animated SVG Threat Condition Radial Gauge
- Interactive Purdue Model (`L4/5` through `L0`) conduit topology with animated data-flow streams and click-to-filter zones
- 7-Day signal velocity spline chart with interactive tooltips
- Clickable sector exposure bars and Protocols / MITRE ATT&CK for ICS matrix switcher
- Slide-over intelligence inspector drawer with NVD CVE links and source corroboration
- Full sortable ICS Advisory and KEV watchlist table plus 24-source feed health monitor
