# MT-Lab OT Daily Brief (2027-01-01)

Generated: Jan 1, 2027 12:27 CST | Threat Condition: **CRITICAL (89/100)**

> 21 critical and 16 high-priority OT signals across Cross-Sector OT, with 17 KEV alerts and 48 advisories tracked.

## Snapshot
- Active OT/ICS signals: **90** (20 in past 7 days)
- Advisories & CVEs: **48** (38 unique CVEs, **17** CISA KEV matches)
- Severity split: **21** critical, **16** high
- Feed health: **23/24** sources online

## Executive Takeaways
- Tracking 90 verified OT/ICS signals (20 in the past 7 days) across 23 of 24 live intelligence feeds.
- 48 vendor and government advisories are active in this cycle, including 17 CISA Known Exploited Vulnerability matches requiring triage.
- Highest exposure clusters sit in Cross-Sector OT and Purdue L4/5, led by mentions of Siemens, Nozomi Networks, Phoenix Contact.
- Priority watch item: SSA-252411: Authentication Bypass Vulnerability in Industrial Edge Management (CVSS 9.6).

## Top 12 Priority Briefings
- **[SSA-252411: Authentication Bypass Vulnerability in Industrial Edge Management](https://cert-portal.siemens.com/productcert/html/ssa-252411.html)** (Siemens ProductCERT, Dec 31, 6:00 CST, CRITICAL, CVSS 9.6)
  A flaw was found in Keycloak. When completing an identity provider broker login flow, Keycloak records that the flow was finished in the authentication session without tracking which user completed it. A remote attacker with a valid brokered account can manipulate the active user in the session to bypass authentication, allowing them to log in as any local user, including realm administrators...
- **[SSA-166980: PHP2Shell Vulnerabilities in Siemens Products](https://cert-portal.siemens.com/productcert/html/ssa-166980.html)** (Siemens ProductCERT, Dec 29, 6:00 CST, CRITICAL, CVSS 9.8, KEV)
  PHP uses longjmp() for out-of-memory (OOM) errors to exit the current context and abort handling of the request. Some contexts may not properly account for this scenario and leave request memory in an uninitialized state before performing an allocation. The subsequent request cleanup procedure may read or branch on this memory. Multiple OOM strategies can consistently trigger this condition...
- **[SSA-723487: RADIUS Protocol Susceptible to Forgery Attacks (CVE-2024-3596) - Impact to SCALANCE, RUGGEDCOM and Related Products](https://cert-portal.siemens.com/productcert/html/ssa-723487.html)** (Siemens ProductCERT, Dec 29, 6:00 CST, CRITICAL, CVSS 9.0)
  RADIUS Protocol under RFC 2865 is susceptible to forgery attacks by a local attacker who can modify any valid Response (Access-Accept, Access-Reject, or Access-Challenge) to any other response using a chosen-prefix collision attack against MD5 Response Authenticator signature.
- **[SSA-135195: Multiple IIS Vulnerabilities in Siemens Industrial Products](https://cert-portal.siemens.com/productcert/html/ssa-135195.html)** (Siemens ProductCERT, Dec 16, 6:00 CST, CRITICAL, CVSS 9.8, KEV)
  Improper resolution of path equivalence in Microsoft Internet Information Services allows an unauthorized attacker to execute code over a network. Improper control of generation of code ('code injection') in .NET Framework allows an unauthorized attacker to execute code over a network.
- **[KEV: CVE-2026-149566 Broadcom VMware vCenter: OS Command Injection Vulnerability](https://nvd.nist.gov/vuln/detail/CVE-2026-149566)** (CISA KEV Catalog, Dec 29, 6:00 CST, CRITICAL, KEV)
  Broadcom VMware vCenter contains an OS command injection vulnerability in the sendmail workflow that allows an authenticated attacker with administrative privileges and network access to execute arbitrary commands on vCenter. Federal remediation due date: 2027-01-02. Known ransomware use: Unknown.
- **[SSA-096728: Multiple Vulnerabilities in RUGGEDCOM ROS Devices](https://cert-portal.siemens.com/productcert/html/ssa-096728.html)** (Siemens ProductCERT, Dec 29, 6:00 CST, HIGH, CVSS 7.4)
  Affected devices do not properly validate the signature algorithm of TLS certificates, accepting certificates signed with cryptographically weak algorithms (MD5, SHA1_RSA, SHA224_RSA) during TLS handshake processing. This could allow an unauthenticated remote attacker to perform a man-in-the-middle attack against the TLS server of the affected device, compromising the confidentiality and...
- **[SSA-995096: Denial-of-Service Vulnerability in RUGGEDCOM ROS Devices](https://cert-portal.siemens.com/productcert/html/ssa-995096.html)** (Siemens ProductCERT, Dec 29, 6:00 CST, HIGH, CVSS 7.5)
  Affected devices do not properly limit resources allocated to unauthenticated management connections, allowing connections to remain open indefinitely without timing out. This could allow an unauthenticated remote attacker to deny access to the device's network management interfaces for as long as the attacker keeps the connection open.
- **[Industrial Automation Giant Phoenix Contact Hit by Cyberattack](https://www.securityweek.com/industrial-automation-giant-phoenix-contact-hit-by-cyberattack/)** (SecurityWeek ICS/OT, Dec 29, 2:22 CST, HIGH)
  The German company has taken IT systems offline after hackers stole data in what appears to be preparation for a ransomware attack. The post Industrial Automation Giant Phoenix Contact Hit by Cyberattack appeared first on SecurityWeek .
- **[ICSA-26-349-02: Mitsubishi Electric GX Works3](https://www.cisa.gov/news-events/ics-advisories/icsa-26-349-02)** (CISA ICS Advisories (CSAF), Dec 23, 12:18 CST, HIGH, CVSS 8.8)
  Authentication Bypass Using an Alternate Path or Channel (CWE-288) vulnerability in GX Works3 allows a local attacker to bypass Block Password authentication by directly opening the control program information stored in GX Works3 project files, and then view, tamper with, destroy, or delete the protected control programs information.
- **[SSA-810379: Java4Shell Vulnerability in Siemens Products](https://cert-portal.siemens.com/productcert/html/ssa-810379.html)** (Siemens ProductCERT, Dec 20, 6:00 CST, HIGH, CVSS 8.1)
  Vulnerability in the Oracle Java SE, Oracle GraalVM for JDK, Oracle GraalVM Enterprise Edition product of Oracle Java SE (component: Compiler). Supported versions that are affected are Oracle Java SE: 8u511b33-perf, 17.0.21.0.3, 21.0.13.0.3, 25.0.5.0.3, 27.0.1.0.3; Oracle GraalVM for JDK: 17.0.21.0.3 and 21.0.13.0.3; Oracle GraalVM Enterprise Edition: 21.3.20.0.3. Difficult to exploit...
- **[Dragos outlines four eras of OT cyber threats, as AI is lowering barriers for attackers raising critical infrastructure exposure](https://industrialcyber.co/industrial-cyber-attacks/dragos-outlines-four-eras-of-ot-cyber-threats-as-ai-is-lowering-barriers-for-attackers-raising-critical-infrastructure-exposure/)** (Industrial Cyber, Dec 21, 2:15 CST, HIGH)
  Industrial cybersecurity firm Dragos warned that artificial intelligence is accelerating evolution of operational technology (OT) cyber threats, lowering technical barriers for attackers, expanding pool of potential adversaries and increasing speed and scale of attacks against critical infrastructure. This comes as malware showing clear signs of AI assistance disrupted hundreds of internet-exposed controllers...
- **[ICSA-26-344-01: Cirrus Link Solutions, LLC. MQTT Engine module for Inductive Automation Ignition](https://www.cisa.gov/news-events/ics-advisories/icsa-26-344-01)** (CISA ICS Advisories (CSAF), Dec 10, 6:00 CST, CRITICAL, CVSS 9.8)
  The database account is an administrator account with an empty password. An attacker who can reach the port can connect without credentials and run arbitrary SQL. Because the account has administrator rights, the attacker can also run arbitrary Java code inside the Ignition Gateway process, with that process's privileges. The database server has a management password built into the software...

## ICS Advisory & KEV Watchlist
| ID / CVE | Title | Vendor | CVSS | KEV | Purdue |
| :--- | :--- | :--- | :--- | :--- | :--- |
| SSA-252411 | [SSA-252411: Authentication Bypass Vulnerability in Industrial Edge Management](https://cert-portal.siemens.com/productcert/html/ssa-252411.html) | Siemens | 9.6 | No | L3 |
| SSA-166980 | [SSA-166980: PHP2Shell Vulnerabilities in Siemens Products](https://cert-portal.siemens.com/productcert/html/ssa-166980.html) | Siemens | 9.8 | Yes | L1, L2 |
| SSA-723487 | [SSA-723487: RADIUS Protocol Susceptible to Forgery Attacks (CVE-2024-3596) - Impact to SCALANCE, RUGGEDCOM and Related Products](https://cert-portal.siemens.com/productcert/html/ssa-723487.html) | Siemens | 9.0 | No | L1, L2 |
| SSA-135195 | [SSA-135195: Multiple IIS Vulnerabilities in Siemens Industrial Products](https://cert-portal.siemens.com/productcert/html/ssa-135195.html) | Siemens | 9.8 | Yes | L1, L2 |
| CVE-2026-149566 | [KEV: CVE-2026-149566 Broadcom VMware vCenter: OS Command Injection Vulnerability](https://nvd.nist.gov/vuln/detail/CVE-2026-149566) | Multiple / ICS | N/A | Yes | L4/5 |
| SSA-096728 | [SSA-096728: Multiple Vulnerabilities in RUGGEDCOM ROS Devices](https://cert-portal.siemens.com/productcert/html/ssa-096728.html) | Siemens | 7.4 | No | L1, L2 |
| SSA-995096 | [SSA-995096: Denial-of-Service Vulnerability in RUGGEDCOM ROS Devices](https://cert-portal.siemens.com/productcert/html/ssa-995096.html) | Siemens | 7.5 | No | L1, L2 |
| ICSA-26-349-02 | [ICSA-26-349-02: Mitsubishi Electric GX Works3](https://www.cisa.gov/news-events/ics-advisories/icsa-26-349-02) | Mitsubishi Electric | 8.8 | No | L1, L2 |
| SSA-810379 | [SSA-810379: Java4Shell Vulnerability in Siemens Products](https://cert-portal.siemens.com/productcert/html/ssa-810379.html) | Siemens | 8.1 | No | L4/5 |
| ICSA-26-344-01 | [ICSA-26-344-01: Cirrus Link Solutions, LLC. MQTT Engine module for Inductive Automation Ignition](https://www.cisa.gov/news-events/ics-advisories/icsa-26-344-01) | Multiple / ICS | 9.8 | No | L2, L3.5 |
| CVE-2026-151754 | [KEV: CVE-2026-151754 Barracuda Networks Email Security Gateway (ESG): Barracuda Email Security Gateway OS Command Injection Vulnerability](https://nvd.nist.gov/vuln/detail/CVE-2026-151754) | Multiple / ICS | N/A | Yes | L3.5, L4/5 |
| CVE-2026-142383 | [KEV: CVE-2026-142383 Fortinet FortiWeb: Path Traversal Vulnerability](https://nvd.nist.gov/vuln/detail/CVE-2026-142383) | Fortinet | N/A | Yes | L4/5 |
| CVE-2026-131524 | [KEV: CVE-2026-131524 Cisco Secure Firewall Adaptive Security Appliance (ASA) Software and Secure Firewall Threat Defense (FTD) Software: Heap-based Buffer Overflow Vulnerability](https://nvd.nist.gov/vuln/detail/CVE-2026-131524) | Cisco | N/A | Yes | L3.5, L4/5 |
| ICSA-26-351-09 | [ICSA-26-351-09: Tycon Systems TPDIN-SC48-20](https://www.cisa.gov/news-events/ics-advisories/icsa-26-351-09) | Multiple / ICS | 10.0 | No | L1, L3.5 |
| CVE-2026-146879 | [KEV: CVE-2026-146879 Mitel MiCollab: Use of Hard-coded Credentials Vulnerability](https://nvd.nist.gov/vuln/detail/CVE-2026-146879) | Multiple / ICS | N/A | Yes | L4/5 |

## Source Health
- `OK` **CERT@VDE**: 25 OT / 25 raw (3169 ms)
- `OK` **CISA KEV Catalog**: 15 OT / 15 raw (5239 ms)
- `OK` **Siemens ProductCERT**: 12 OT / 12 raw (4891 ms)
- `OK` **SecurityWeek ICS/OT**: 10 OT / 10 raw (1530 ms)
- `OK` **Industrial Cyber**: 9 OT / 9 raw (2668 ms)
- `OK` **Waterfall Security**: 8 OT / 10 raw (2510 ms)
- `OK` **OT Research Labs Watch**: 7 OT / 7 raw (1482 ms)
- `OK` **Kaspersky ICS CERT**: 6 OT / 25 raw (2940 ms)
- `OK` **OT Cyber Policy & Incidents Wire**: 6 OT / 6 raw (552 ms)
- `OK` **Dale Peterson (ICS Catalyst)**: 5 OT / 10 raw (2000 ms)
- `OK` **CISA ICS Advisories (CSAF)**: 4 OT / 4 raw (2808 ms)
- `OK` **CyberScoop**: 1 OT / 10 raw (599 ms)
- `OK` **Dark Reading**: 1 OT / 25 raw (1667 ms)
- `OK` **Google Threat Intel (Mandiant)**: 1 OT / 20 raw (2886 ms)
- `OK` **Palo Alto Unit 42**: 1 OT / 15 raw (630 ms)
- `OK` **Cisco Talos**: 0 OT / 15 raw (1000 ms)
- `OK` **Claroty Team82**: 0 OT / 25 raw (935 ms)
- `OK` **Microsoft Security Blog**: 0 OT / 10 raw (4033 ms)
- `OK` **NIST Cybersecurity Insights**: 0 OT / 25 raw (507 ms)
- `OK` **SANS Internet Storm Center**: 0 OT / 10 raw (459 ms)
- `OK` **The Hacker News**: 0 OT / 25 raw (594 ms)
- `OK` **The Record**: 0 OT / 5 raw (211 ms)
- `OK` **Utility Dive**: 0 OT / 10 raw (235 ms)
- `ERROR` **BleepingComputer**: 0 OT / 0 raw (313 ms)
