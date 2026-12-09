# Monetization Models and Market Size for MAVForge (open-source MAVLink dialect IDE/toolkit), as of Dec 2026

Research note conventions: dates are attached to numbers where known. "LOW-QUALITY" flags data from aggregators, job boards, pricing trackers, or vendor-marketing SEO blogs. The research environment could not fetch foxglove.dev or buf.build directly (network allowlist), so their pricing comes from search snippets of their own pages/blog posts plus third-party trackers.

## 1. Comparable companies: models, pricing, funding

### Takeaway
The best analogues are robotics dev-tool SaaS companies (Foxglove, Buf) that keep a free/open core and charge per developer seat plus metered usage, with custom-priced Enterprise (SSO, single-tenant/self-hosted) as the real revenue driver. Drone-specific money is concentrated in platform/OS companies selling to defense (Auterion). Protocol foundations (Dronecode, ArduPilot) fund themselves with membership/partner fees in the $1.5k to $150k/yr range, and protocol stewards like Zubax (Cyphal) monetize through hardware, consulting and conformance, not through the protocol itself.

### Cited Findings
**Foxglove (robotics visualization/observability; closest dev-tool analogue)**
- Nov 12, 2025: raised a $40M Series B led by Bessemer Venture Partners, with Eclipse and Amplify participating — [BusinessWire](https://www.businesswire.com/news/home/20251112126106/en/Foxglove-Raises-%2440-Million-Series-B-to-Power-the-Future-of-Physical-AI); [Foxglove blog](https://www.foxglove.dev/blog/foxglove-series-b)
- Total raised is more than $58M since its 2021 founding. Named customers include Amazon, Anduril, Chef Robotics, Dexterity, NVIDIA and Shield AI — [The Robot Report](https://www.therobotreport.com/foxglove-raises-40m-scale-data-platform-roboticists/)
- April 2026 pricing change: Pro "now starts at $20/month and includes 1 TB storage plus 3 Developer Seats (previously $126/month for 3 seats)". The Starter plan (capped at 10 users, 100 GB) was deprecated — [Foxglove blog: reduced self-service pricing](https://foxglove.dev/blog/reduced-self-service-pricing)
- The Team plan was renamed Pro, and legacy Starter is closed to new customers — [Foxglove changelog v2.51.0](https://docs.foxglove.dev/changelog/foxglove/v2.51.0)
- Teams with 3 or fewer developer seats don't need a paid plan. There are free "Basic Seats" for viewers. Storage is billed per TB-month and AI usage at $1.00 per million tokens. Enterprise is custom-priced (security, compliance, support). Academic use is free — [Foxglove pricing docs](https://docs.foxglove.dev/docs/pricing); [Foxglove Basic seats blog](https://foxglove.dev/blog/basic-seats)
- Foxglove 2.0 combined a UI change, new pricing and changes to its open-source status. The announcement on ROS Discourse drew community discussion — [Open Robotics Discourse](https://discourse.openrobotics.org/t/foxglove-2-0-integrated-ui-new-pricing-and-open-source-changes/36583)

**Buf (Protobuf schema registry; closest "schema/IDL tooling" analogue)**
- The Buf Schema Registry (BSR) left beta in April 2023 with paid plans and monthly billing by tier. Enterprise is custom-priced with an isolated single-tenant instance. Open-source projects can get free access — [Buf blog: plans & pricing updates](https://buf.build/blog/plans-pricing-updates)
- Sold through AWS Marketplace with contract-based plus usage pricing — [AWS Marketplace listing](https://aws.amazon.com/marketplace/pp/prodview-4novs4ul4h3hg)
- Funding: $94.5M total, Series B, 4 rounds. LOW-QUALITY: from the job aggregator simplify.jobs, not confirmed by a primary source — [simplify.jobs](https://simplify.jobs/c/Buf). Buf has its own post on fundraising — [Buf blog: an update on our fundraising](https://buf.build/blog/an-update-on-our-fundraising)
- Buf's main revenue product has expanded beyond the registry to "Bufstream" (a Kafka-compatible streaming product). Its nav shows "Bufstream" alongside "Schema Registry pricing" — [buf.build/events](https://buf.build/events)

**Auterion (PX4-based drone OS + SDK; defense)**
- Sep 23, 2025: $130M Series B led by Bessemer at a valuation "north of" $600M (per CEO Lorenz Meier). Existing investors Lakestar, Mosaic and Costanoa participated — [Bloomberg](https://www.bloomberg.com/news/articles/2025-09-23/defense-startup-auterion-raises-130-million-to-become-microsoft-for-drones); [Orrick](https://www.orrick.com/de-DE/News/2025/09/Auterion-Raises-130-Million-Series-B-Financing-to-Advance-Combat-Proven-Autonomous)
- It is fulfilling a $50M Pentagon contract to deliver 33,000 AI "strike kits" to Ukraine — [Bloomberg Law](https://news.bloomberglaw.com/ip-law/auterion-raises-130-million-aims-to-be-microsoft-for-drones); [The Robot Report](https://www.therobotreport.com/auterion-raises-130m-build-drone-swarms-defense/)
- Feb 2026: reported to be raising $200M at a $1.2B+ valuation, with sources saying it is profitable — [Resilience Media](https://resiliencemedia.co/auterion-raises-130m-on-a-valuation-north-of-600m-to-swarm-the-drone-market). LOW-QUALITY / unconfirmed: Caplight lists the round as closed on Mar 5, 2026 at $1.2B post-money — [Caplight](https://www.caplight.com/company/auterion)

**Viam (robotics software platform)**
- $45M Series B in Mar 2024 (total $87M) — [Viam press release](https://www.viam.com/press-releases/viam-announces-45m-series-b-funding-for-revolutionary-software-platform-accelerating-ai-data-and-innovation-in-robotics-iot-and-smart-machines)
- $30M Series C on Mar 3, 2025, bringing the total to about $117M — [Viam press release](https://www.viam.com/press-releases/viam-announces-30-million-series-c); [Fortune](https://fortune.com/2025/03/03/mongodb-viam-union-square-ventures-albert-wenger-ai-robotics/)

**Formant (robot fleet management/data)**
- Oct 2023: $21M round led by BMW i Ventures, after an $18M Series A — [TechCrunch](https://techcrunch.com/2023/10/11/formant-is-managing-data-so-robotics-companies-dont-have-to/). CB Insights puts total raised at about $45.25M — [CB Insights](https://www.cbinsights.com/company/formant-1/financials). No public pricing found.

**Freedom Robotics**
- No acquisition found. The last round was a seed in July 2019 with $6.6M raised in total. LOW-QUALITY (aggregators) — [CB Insights compare](https://www.cbinsights.com/compare/formant-1-vs-freedom-robotics)

**Canonical (Ubuntu/ROS)**
- ROS ESM (Expanded Security Maintenance) is sold within Ubuntu Pro. Fleets are steered to "Ubuntu Pro for Devices", which has a one-time fee per device or an annual subscription. Device pricing is by sales quote only — [Ubuntu ROS ESM](https://ubuntu.com/robotics/ros-esm); [Ubuntu Pro for Devices](https://ubuntu.com/pro/devices)
- Public Ubuntu Pro list prices are $25/machine/yr (workstation) and $500/machine/yr (server) — [Ubuntu Pro pricing](https://ubuntu.com/pricing/ubuntu-pro)

**Dronecode Foundation (Linux Foundation; PX4, MAVLink, MAVSDK, QGC)**
- Membership tiers: Platinum $150,000/yr, Gold $50,000/yr, Silver $5,000 to $20,000/yr depending on headcount — [Dronecode membership](https://dronecode.org/membership)
- 2026: new member benefits across tiers (access to flight-tested code, hands-on project support, ecosystem visibility) — [Dronecode announcement](https://dronecode.org/announcing-new-dronecode-membership-benefits-flight-testing-consulting-and-more/)
- Member list — [Dronecode members](https://dronecode.org/our-members/)

**ArduPilot Partners Program**
- Minimum US$1,500 contribution, with $5,000 to $10,000 "typical" for companies that rely on ArduPilot. Partners get a private support channel funded by the program — [ArduPilot partners program](https://ardupilot.org/dev/docs/common-partners-program.html)
- There is a separate free "Commercial Support" directory of consultants. Listing requires contributing to ArduPilot or a related project — [ArduPilot commercial support](https://ardupilot.org/dev/docs/common-commercial-support.html); [Corporate partners](https://ardupilot.org/ardupilot/docs/common-partners.html)

**Zubax / OpenCyphal (protocol-steward business model)**
- Zubax is the main developer/maintainer of Cyphal and sells commercial support, consulting, customization and R&D. The reference implementations are MIT-licensed — [Zubax Cyphal](https://zubax.com/cyphal); [Zubax about](https://zubax.com/about)
- Revenue also comes from hardware (e.g., GNSS modules, motor controllers). The "Cyphal Store" requires products to pass a standards compliance test — [OpenCyphal forum: CyphalStore is live](https://forum.opencyphal.org/t/cyphalstore-is-live/2059). The OpenCyphal consortium offers conformance testing — [OpenCyphal consortium](https://opencyphal.org/consortium). OpenCyphal also takes GitHub Sponsors — [GitHub Sponsors](https://www.Github.com/sponsors/OpenCyphal)
- No Zubax revenue figures are public.

**Vector Informatik (CANoe/CANdb++; industrial bus-tooling analogue)**
- No public list prices. Quotes come only through sales. License types are Device, Named User and Named User Floating, across Desktop/Server/Test Bench editions — [Vector get-info](https://www.vector.com/en/company/get-info/); [license-type compatibility doc (Scribd)](https://www.scribd.com/document/594049965/SoftwareCompatibilityWithVectorLicenseTypes)
- Vector sells "CANoe Server Editions" for CI/test-bench use — [Vector CANoe Server Editions](https://www.vector.com/en/product/canoe-server-editions/)

**API-design tools (Postman / SwaggerHub)**
- Postman 2026 plans: Free (solo only), Solo $9/mo, Team $19/user/mo, Enterprise custom. The legacy Basic/Professional tiers have been removed. LOW-QUALITY: from competitor blog (Apidog) and aggregator snippets, and sources conflict on monthly vs annual billing — [Apidog](https://apidog.com/blog/postman-pricing-2026); [Activepieces](https://www.activepieces.com/blog/postman-pricing-2026-free-team-and-enterprise-plans.md)
- SwaggerHub: no verified public price. Third parties estimate a $90/mo Team plan or "$64.8/user/mo" — LOW-QUALITY — [Toolradar](https://toolradar.com/compare/postman-vs-swaggerhub); [GetApp](https://www.getapp.com/it-management-software/a/swaggerhub/)

**Open-core licensing precedents**
- Grafana Labs relicensed Grafana, Loki and Tempo from Apache 2.0 to AGPLv3. Plugins, agents and some libraries stayed Apache, and Enterprise/Cloud stayed commercial. The CEO Q&A URL is dated April 20, 2021 — [Grafana CEO Q&A](https://grafana.com/blog/2021/04/20/qa-with-our-ceo-on-relicensing/); [Grafana relicensing post](https://grafana.com/blog/grafana-loki-tempo-relicensing-to-agplv3)
- In Aug 2023, HashiCorp moved from MPL 2.0 to BSL 1.1 for future releases. APIs/SDKs stayed MPL. The community forked Terraform into OpenTofu (from 1.5.7). IBM's acquisition of HashiCorp closed Feb 27, 2025 (the date comes from a DEV Community post) — [HashiCorp blog](https://hashicorp.com/blog/hashicorp-adopts-business-source-license); [DEV Community](https://dev.to/vivian-voss/the-terms-you-did-not-sign-hashicorps-bsl-opentofu-and-ibm-36g5)
- Timeline of open-source companies that went proprietary — [TechCrunch, Dec 2024](https://techcrunch.com/2024/12/15/open-source-companies-that-go-proprietary-a-timeline)

### Inferences
- The Foxglove price cut (April 2026: 3 seats from $126/mo to $20/mo) suggests that self-serve seat revenue in robotics dev tools is hard to grow and is mostly a funnel into custom-priced Enterprise contracts (defense customers such as Anduril and Shield AI). MAVForge should expect the same pattern: a cheap or free self-serve tier and money from a handful of enterprise/defense deals.
- Buf is the closest structural analogue (schema language + linter + breaking-change checker + codegen + registry). Its move into Bufstream suggests that a pure schema-registry business was not large enough on its own even for Protobuf, a far bigger ecosystem than MAVLink. A MAVLink-only registry will be a much smaller market.
- Dronecode and ArduPilot fee levels ($1.5k to $150k/yr) are a useful willingness-to-pay floor and ceiling. Drone companies already pay ecosystem "dues" to get support and influence. MAVForge could position as a Dronecode-aligned tool, or try to get its services bundled as a member benefit.
- Vector's model (expensive, quote-only, node-locked/floating licenses plus server/CI editions) shows that industrial bus tooling sustains high prices. That is because it sits in safety and certification workflows, not because the editor itself is valuable.

### Gaps
- Exact current Buf BSR tier prices and Foxglove Enterprise pricing could not be verified (direct fetch of buf.build and foxglove.dev was blocked in this environment).
- No data was gathered on ModalAI (funding/revenue model), GitLab, or Stoplight.
- No Grafana Labs ARR figure was found.
- No public Vector CANoe price was found. Anecdotal prices circulate on forums but nothing citable turned up.
- No figures were found on PX4 consulting firms' revenues, or on Dronecode's total budget or member count.

## 2. Monetization models evaluated for a niche protocol dev tool

### Takeaway
For a solo or small team, the most realistic near-term revenue is services (dialect design, integration, PX4/ArduPilot custom-message work) plus non-dilutive defense R&D funding (SBIR/AFWERX). Durable product revenue most plausibly comes from an enterprise/on-prem (air-gapped) license and a compliance/assurance add-on aimed at defense primes and Blue UAS-oriented OEMs. A hosted per-seat SaaS registry is viable only as a funnel, given how far Foxglove and Postman-type pricing has fallen.

### Cited Findings
- SBIR/STTR has been reauthorized through Sep 30, 2031 (Small Business Innovation and Economic Security Act of 2026) — [AFRL news, 2026](https://www.afrl.af.mil/News/Article/4473004/afwerx-spacewerx-open-new-sbirsttr-solicitations-following-reauthorization/); [AFWERX webinar Q&A PDF](https://afwerx.com/wp-content/uploads/26-0423-SBIR_STTR-Reauthorization-Webinar-QA-_Final-1.pdf)
- Award sizes as of 2026: Phase I up to $323,090 and Phase II up to $2.2M without SBA approval — [ExecutiveGov](https://www.executivegov.com/articles/space-force-sbir-sttr-research-development-robert-antypas). AFWERX Specific Topic pages show a Phase I max of $200K over 6 months and Direct-to-Phase II up to $2M over 24 months — [AFWERX specific topic](https://afwerx.com/divisions/sbir-sttr/specific-topic/). STRATFI/Phase IIB goes up to $30M with 1:1 matching — [AFWERX get funded](https://afwerx.com/get-funded/)
- AFWERX is shifting away from technology-agnostic open topics to a "focused open topic" model with fewer open-topic awards and more Phase IIs. DAF SBIR 27.BZ Release 1 pre-released Oct 7, 2026 and closed Nov 25, 2026 — [AFWERX webinar Q&A PDF](https://afwerx.com/wp-content/uploads/26-0423-SBIR_STTR-Reauthorization-Webinar-QA-_Final-1.pdf); [Post-reauth webinar slides](https://afwerx.com/wp-content/uploads/Post-Reauth-Webinar_CLEARED_AFRL-2026-1966-2.pdf)
- The Blue UAS Framework is DoD's catalog of NDAA-compliant UAS components *and software*. Feb 2025 additions included Athena's computer-vision software and ARK Electronics' flight controller — [DIU Blue UAS](https://diu.mil/blue-uas); [ExecutiveGov, Feb 2025](https://executivegov.com/2025/02/diu-blue-uas-list-framework-37-drones-components/)
- The Blue UAS Cleared List moved from DIU to DCMA (transfer effective Jan 1, 2026) — [DIU](https://www.diu.mil/latest/dius-blue-uas-list-to-transition-to-dcma); [DCMA](https://www.dcma.mil/News/Article/4305554/dcmas-blue-list-scales-innovation-warfighter-lethality/)
- The FCC's January 2026 order exempts Blue-list UAS and critical components until Jan 1, 2027 — [FCC DA-26-22A1](https://docs.fcc.gov/public/attachments/DA-26-22A1.txt)
- Canonical's ROS ESM shows that "security maintenance of open source for commercial fleets" is a sellable SKU in robotics (per-device, quote-based) — [Ubuntu ROS ESM](https://ubuntu.com/robotics/ros-esm)
- The protocol-steward model (Zubax/Cyphal) monetizes support, consulting, conformance testing and a certified-products store. The protocol and reference code stay MIT — [Zubax Cyphal](https://zubax.com/cyphal); [CyphalStore](https://forum.opencyphal.org/t/cyphalstore-is-live/2059)
- ArduPilot's partner program sells "priority support access" as its core benefit for $1.5k to $10k/yr — [ArduPilot partners program](https://ardupilot.org/dev/docs/common-partners-program.html)

### Inferences (fit assessment of each model for MAVForge)
- **Open-core (free CLI/studio, paid team features): medium fit.** It works as a distribution engine, but per-seat prices in adjacent tools are low (Foxglove Pro at $20/mo for 3 developers; Postman Team at about $19/user/mo per low-quality sources). The number of teams authoring custom MAVLink dialects is likely in the hundreds to low thousands (see section 3), so self-serve seat revenue alone is unlikely to exceed low six figures/yr. This is an estimate, not sourced.
- **Hosted SaaS registry/CI: low-to-medium fit.** Buf's experience suggests registries need a very large ecosystem. Defense customers, who have the money, will often refuse multi-tenant SaaS. The best SaaS hook is CI checks (compatibility and breaking-change gating) as a GitHub App.
- **Enterprise/on-prem, air-gapped license: high fit.** It matches Buf Enterprise (single-tenant) and Foxglove Enterprise (custom), and the defense customer concentration seen at Foxglove and Auterion. Price per org/site, not per seat.
- **Compliance/assurance artifacts: high value, high effort.** Plausible SKUs include:
  - qualification kits for the code generator under DO-330/DO-178C
  - SBOM/provenance for NDAA/Blue UAS submissions
  - MAVLink 2 message-signing configuration and validation
  - Remote ID (ASTM F3411) message conformance checks
  
  Vector-style tools show that certification-adjacent tooling commands high prices. No sourced pricing for DO-330 tool-qualification kits was found (gap).
- **Services/consulting: highest near-term fit for a solo founder.** Custom dialect design, PX4/ArduPilot/QGC integration and MAVSDK plugin work. Benchmarks are thin (section 4).
- **Non-dilutive grants: high fit for defense.** An SBIR Phase I of up to about $200K to $323K and a Phase II of up to about $2M to $2.2M dwarf likely early SaaS revenue. The shift away from open topics means proposals must target a specific topic (e.g., interoperability or C2 protocols for sUAS).
- **Foundation alignment: low cash, high distribution.** Hosting under or partnering with Dronecode (MAVLink's home) gives credibility. Membership costs money rather than earning it.
- **Training/courses and plugin/dialect marketplace: low fit** at this ecosystem size. A marketplace needs many third-party authors. A conformance or "certified dialect" mark (Cyphal-store style) could be more valuable than a marketplace.

### Gaps
- No sourced pricing for DO-330 tool qualification kits, or for comparable codegen qualification (e.g., qualified code generators in other domains).
- No sourced evidence of NLnet/NGI grants funding drone or MAVLink tooling, and no Dronecode grant program details were collected.
- No Hacker News or a16z COSS essays were retrieved in this pass.
- The MAVLink 2 signing and ASTM F3411 Remote ID compliance angles were not researched with sources.

## 3. Market size: drone software, UAS market, defense spending, ecosystem size

### Takeaway
Market-research estimates for "drone software" in 2030 range from about $7.8B to $24.4B. Definitions differ so much that the numbers are only directional. Total UAS market estimates cluster around $40B to $58B by 2030. The real tailwind is defense: Ukraine produced roughly 4M drones in 2025 with 500+ domestic makers, and the US FY2027 request proposes a historic jump in drone/autonomy funding (about $54.6B for DAWG, about $75B drone + counter-drone in total; not yet enacted as of research date). The addressable market for a MAVLink dialect tool is a thin slice of this: the engineering teams at OEMs and integrators building PX4/ArduPilot/MAVLink systems.

### Cited Findings
**Drone software market (vendor research reports; all are paid-report summaries and should be treated as low-to-medium quality)**
- Grand View Research: $9.27B (2024), rising to $24.39B by 2030 at a 16.0% CAGR (2025-2030) — [Grand View Research press release](https://www.grandviewresearch.com/press-release/global-drone-software-market)
- MarketsandMarkets: $11.2B by 2027 at a 17.1% CAGR (report AS 5006, published Jun 2022; dated) — [MarketsandMarkets](https://www.marketsandmarkets.com/Market-Reports/drone-software-market-155553392.html)
- KBV Research: $19.1B by 2030 at an 18% CAGR — [MarketResearch.com/KBV](https://www.marketresearch.com/Knowledge-Business-Value-KBV-Research-v4085/Global-Drone-Software-Size-Share-35322901)
- Polaris: $17.87B by 2030 — [MarketResearch.com/Polaris](https://marketresearch.com/Polaris-Market-Research-Consulting-LLP-v4237/Drone-Software-Share-Size-Trends-33245447)
- Global Industry Analysts: $16.7B by 2030 — [MarketResearch.com/GIA](https://www.marketresearch.com/Global-Industry-Analysts-v1039/Drone-Software-33246960)
- Strategic Market Research: $2.5B (2024), rising to $7.8B by 2030 at a 20.8% CAGR — [Strategic Market Research](https://strategicmarketresearch.com/market-report/drone-software-market). These estimates conflict roughly 3x with each other.

**Total drone/UAS market**
- Drone Industry Insights: the global commercial drone market is $40.6B in 2025, rising to $57.8B by 2030 (about 7.3% CAGR, own calculation) — [Droneii](https://droneii.com/project/drone-market-size-and-growth-2025-2030); [Droneii market growth 2025](https://droneii.com/drone-market-growth-in-2025-and-beyond)
- MarketsandMarkets: the UAV market is $26.12B (2025), rising to $40.56B by 2030 at a 9.2% CAGR — [MarketsandMarkets UAV](https://www.marketsandmarkets.com/Market-Reports/unmanned-aerial-vehicles-uav-market-662.html)
- Mordor Intelligence gives inconsistent figures across its own listings: $8.44B (2025) rising to $14.52B (2031), versus $41.79B (2025) rising to $89.70B (2030). LOW-QUALITY / inconsistent — [Mordor](https://www.mordorintelligence.com/industry-reports/drones-market?utm_id=AB_Newswire)

**Defense spending**
- US FY2027 request (April 2026): about $54.6B for the Defense Autonomous Warfare Group (DAWG, Replicator's successor). Of that, $1B is in the base budget and $53.6B in reconciliation. Total drone + counter-drone is about $75B, 42% above the prior year. The request is not enacted — [Breaking Defense](https://breakingdefense.com/2026/04/pentagon-officials-broadly-detail-55-billion-drone-plan-under-dawg/); [Bloomberg](https://www.bloomberg.com/news/articles/2026-04-21/pentagon-seeks-75-billion-for-drones-in-record-defense-budget); [Defense One](https://www.defenseone.com/ideas/2026/05/pentagons-54-billion-bet-autonomous-warfare/413735/)
- FY2026: $13.4B requested for autonomous systems and $3.1B for counter-drone — [DefenseScoop, Jun 2025](https://defensescoop.com/2025/06/26/dod-fy26-budget-request-autonomy-unmanned-systems/). The FY26 DAWG-equivalent pot was $1.5B, making FY27 a 1,247% increase — [Breaking Defense](https://breakingdefense.com/2026/04/pentagon-officials-broadly-detail-55-billion-drone-plan-under-dawg/)
- Replicator requested $500M in FY2025. It was moved to SOCOM in late 2025 and absorbed into DAWG. The separate Drone Dominance Program targets 200,000 small autonomous platforms by 2027 — [Task & Purpose](https://taskandpurpose.com/news/pentagon-drones-dawg/); [Forecast International](https://dsm.forecastinternational.com/2026/05/21/a-new-dawg-in-the-fight-the-pentagons-54-billion-bet-on-autonomous-warfare/)
- Ukraine:
  - About 4M drones produced per year as of Nov 2025 — [Ukrainska Pravda citing Bloomberg](https://www.pravda.com.ua/eng/news/2025/11/12/8006961)
  - The government claims capacity of 8M+ FPV drones/yr as of Jan 2026 (capacity, not output) — [RNBO](https://www.rnbo.gov.ua/en/Diialnist/7370.html)
  - Domestic drone manufacturers grew from about 10 in 2022 to 500+ by 2025 (Fedorov) — [Kyiv Post](https://www.kyivpost.com/post/80328)
  - A $1.1B EU drone deal and a "10M drones in 2026" claim come from TechRadar, which is secondary — [TechRadar](https://techradar.com/pro/ukraine-confirms-it-will-produce-10-million-drones-in-2026-rising-to-20-million-as-it-signs-a-massive-usd1-1-billion-drone-deal-with-the-eu)

### Inferences
- Bottom-up TAM (author's estimate, not sourced): suppose about 500 to 2,000 organizations worldwide (OEMs, integrators, defense primes, research labs) maintain custom MAVLink messages. At an average of $5k to $30k/yr each for tooling plus support, a realistic serviceable market for MAVForge is roughly $2.5M to $60M/yr, of which a solo founder could plausibly capture $100k to $1M ARR. Defense/air-gapped deals sit at the high end. Validate this with interviews and Dronecode member counts.
- Ukraine's manufacturer count (500+) is a concrete signal of many small OEMs, many of them ArduPilot/PX4/MAVLink-based. Selling to them involves payment-capacity, language and export-control complications.
- US FY27 numbers are requests. Money flows to platform/prime vendors first. Tooling vendors capture it indirectly via primes, OEMs, SBIR or OTA subcontracts.

### Gaps
- No sourced count of PX4 or ArduPilot developers or of companies building on them (GitHub contributor counts and Dronecode member counts were not retrieved).
- No sourced count of drone OEMs worldwide outside Ukraine.
- No EU-level defense drone budget figures were collected (e.g., EDIP or the "drone wall" initiatives).
- No market-sizing figure exists specifically for "drone communication protocols/dev tooling". The MarketsandMarkets "drone communication" report appeared in results but was not examined.

## 4. Willingness to pay (evidence of what drone/robotics teams pay)

### Takeaway
Hard evidence is thin. The strongest signals are: ecosystem dues ($1.5k to $150k/yr), robotics dev-tool seat prices ($20/mo for 3 seats at Foxglove Pro; custom Enterprise), Auterion's $50M contract for 33,000 kits (about $1.5k/kit, mostly hardware), and freelance PX4 rates of $20 to $120/hr on Upwork (low-quality, client budgets). Enterprise and defense contracts are quote-only everywhere, so validate through customer discovery.

### Cited Findings
- Dronecode: $5k to $150k/yr membership — [Dronecode membership](https://dronecode.org/membership)
- ArduPilot partners: $1.5k minimum, $5k to $10k typical — [ArduPilot partners program](https://ardupilot.org/dev/docs/common-partners-program.html)
- Foxglove Pro: $20/mo including 3 developer seats (Apr 2026). It was previously $126/mo for 3 seats (about $42/seat/mo) — [Foxglove blog](https://foxglove.dev/blog/reduced-self-service-pricing)
- Upwork client budgets: an "expert" drone-systems consultant at $50 to $120/hr, and a PX4/Gazebo simulation developer at $20 to $50/hr. LOW-QUALITY: these are client-posted budgets, not market rates — [Upwork listing 1](https://www.upwork.com/freelance-jobs/apply/Drone-Systems-Consultant-Custom-Ground-Vehicle-Quadcopter-Projects_~022074341407857245671/); [Upwork listing 2](https://www.upwork.com/freelance-jobs/apply/PX4-Gazebo-Developer-Running-Track-Pacing-Simulation-Software-Only_~022118574780074805461/)
- Companies post on the PX4 forum seeking "paid PX4 assistance" for custom VTOL work, open to hourly or project pricing — [PX4 Discuss](https://discuss.px4.io/t/paid-px4-assistance-needed-for-custom-tilt-rotor-vtol/48969)
- Auterion's $50M Pentagon contract for 33,000 strike kits — [Bloomberg Law](https://news.bloomberglaw.com/ip-law/auterion-raises-130-million-aims-to-be-microsoft-for-drones)
- Ubuntu Pro list price is $25/workstation/yr or $500/server/yr. Robotics device pricing is by quote — [Ubuntu Pro pricing](https://ubuntu.com/pricing/ubuntu-pro)
- Postman Team is about $19/user/mo (LOW-QUALITY secondary) — [Apidog](https://apidog.com/blog/postman-pricing-2026)

### Inferences
- Pricing hypothesis (needs validation; not sourced):
  - Free OSS CLI/studio.
  - Team/Pro at about $15 to $40/dev/mo for hosted registry and CI checks, or a flat team price in line with Foxglove's.
  - Enterprise/air-gapped at about $15k to $75k/yr per organization.
  - Compliance/qualification packs priced per program, in the five-to-six figures.
  - Consulting at $100 to $200/hr ($800 to $1,600/day) for US/EU senior PX4/MAVLink work. The upper bound is an estimate, since the only sourced data are Upwork budgets topping out at $120/hr.
- Ecosystem dues are a good anchor for pricing conversations: a company already paying ArduPilot $5k to $10k/yr for support will understand a $5k to $20k/yr MAVForge support/enterprise subscription.

### Gaps
- No published PX4/ArduPilot consultancy day rates from established firms. Known firms exist but none publish rates.
- No contract sizes for dev-tool purchases by drone OEMs.
- No survey data on robotics dev-tool spending.

## 5. Risks: licensing, MAVLink codegen licensing, export controls

### Takeaway
MAVLink's own split (generator LGPL, generated code MIT) means MAVForge's generated outputs must stay permissively licensed to be adopted. The open-core boundary should be drawn around hosted, enterprise and compliance features, not around codegen output. Publicly released open-source software is generally "published" and outside the EAR, but encryption functionality and non-public enterprise/defense builds or services can bring EAR/ITAR obligations back.

### Cited Findings
- pymavlink is LGPL v3+, but "source code generated by generator/mavgen.py is available under the permissive MIT License" — [pymavlink on PyPI](https://pypi.org/project/pymavlink); [ArduPilot/pymavlink GitHub](https://github.com/ArduPilot/pymavlink)
- MAVLink C headers are generated as MIT-licensed, header-only code usable in closed-source applications. This characterization comes from fork READMEs, not the official COPYING file, so verify — [MAVLink fork README](https://github.com/PX4-Works/mavlink)
- EAR §734.7: unclassified software "made available to the public without restrictions" is "published" and not subject to the EAR. The Linux Foundation treats its OSS projects as published — [eCFR §734.7](https://www.ecfr.gov/current/title-15/subtitle-B/chapter-VII/subchapter-C/part-734/section-734.7); [Linux Foundation: EAR and OSS](https://bestpractices.linuxfoundation.org/export/ear-oss.html)
- Exception: publicly available encryption software under ECCN 5D002 has extra conditions (§742.15(b)), and a BIS/NSA notification may be needed for non-standard crypto — [BIS: encryption items not subject to EAR](https://www.bis.gov/learn-support/encryption-controls/encryption-items-not-subject-to-ear); [Linux Foundation guide](https://bestpractices.linuxfoundation.org/export/ear-oss.html)
- An item is not publicly available "merely because it incorporates or calls to publicly available open source code". Downstream non-public derivatives must be evaluated on their own — [Linux Foundation guide](https://bestpractices.linuxfoundation.org/export/ear-oss.html)
- Relicensing backlash risk: HashiCorp's BSL move (2023) led to the OpenTofu fork. Grafana chose AGPLv3 for core while keeping plugins and agents Apache — [HashiCorp blog](https://hashicorp.com/blog/hashicorp-adopts-business-source-license); [ITPro analysis](https://www.itpro.com/uk/software/open-source/analysis-hashicorp-prioritizes-its-business-with-bsl-license-switch-but-community-upset-cannot-be-ignored); [Grafana relicensing](https://grafana.com/blog/grafana-loki-tempo-relicensing-to-agplv3)

### Inferences
- License recommendation (reasoned, not legal advice):
  - Keep generated code and runtime libraries MIT/Apache-2.0 so they match MAVLink norms. OEMs and defense customers will reject copyleft in flight code.
  - The core studio/CLI can be Apache-2.0, which favors adoption and Dronecode alignment, or AGPL, which protects against hosted clones. AGPL may deter defense and enterprise users and complicate Dronecode/PX4 integration.
  - Choose a license at launch. Relicensing later (HashiCorp-style) risks a community fork in a small ecosystem.
- MAVLink 2 message signing uses SHA-256-based authentication. Signing/crypto features are probably standard, non-proprietary crypto, but check the 5D002 analysis before adding encryption features (author's inference; not researched with sources).
- Defense services (custom integration for weapons-related UAS, or training foreign persons on defense articles) may trigger ITAR "defense services" rules, separately from the OSS code's EAR status. Get export-control counsel before taking defense consulting or selling to non-US defense customers, including Ukraine. ITAR specifics were not researched with sources (see gaps).

### Gaps
- MAVLink's official repository COPYING/license text was not fetched directly. Confirm the exact LGPL/MIT split from the official mavlink/mavlink repo.
- ITAR (22 CFR 120-130) treatment of public-domain software and "defense services" was not researched with sources.
- No source was found on the export classification of MAVLink-specific tooling.
