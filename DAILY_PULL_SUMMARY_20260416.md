# CourtReady Daily Court Decision Pull — April 16, 2026

## Status: PARTIAL ✓ (CourtListener ✓ | nycourts.gov ⚠ BLOCKED)

---

## Results by Source

### CourtListener RSS (New York Appellate Courts) ✓ COMPLETED
- **Opinions processed**: 60 (past 2 weeks)
- **Criminal cases filtered**: 28
- **Civil opinions**: 32
- **MEDIUM/HIGH tier**: 32
- **New leads added**: **0** _(all already in queue)_

**Note**: The 32 medium/high tier opinions from the past two weeks were all duplicates of cases already scored and queued. No new decisions from CourtListener today.

---

### nycourts.gov Direct Scraper (NY Appellate Divisions 1–4) ⚠ BLOCKED

The `nycourts_scraper.py` script could not complete because nycourts.gov is blocking requests from cloud server IPs with a **403 Forbidden** error. This is by design — nycourts.gov restricts automated access to prevent scraping from datacenters.

**To complete this step:**
Run the following commands **on your local Mac** (not on the cloud server):

```bash
cd ~/[your-pipeline-path]

python3 nycourts_scraper.py pull --dept 1 --append analyzed_cases.json
python3 nycourts_scraper.py pull --dept 2 --append analyzed_cases.json
python3 nycourts_scraper.py pull --dept 3 --append analyzed_cases.json
python3 nycourts_scraper.py pull --dept 4 --append analyzed_cases.json
```

This will:
- Scrape each Appellate Division index page
- Pull full text for all civil decisions
- Score each case (ruling type + keywords)
- Filter criminal cases automatically
- Merge new MEDIUM/HIGH tier leads into `analyzed_cases.json`
- Report how many new leads were added

---

## Current Queue Status

| Metric | Value |
|--------|-------|
| **Total cases** | 438 |
| **HIGH tier** | 149 (34%) |
| **MEDIUM tier** | 289 (66%) |
| **LOW tier** | 0 |

### By Source

| Source | Count | Notes |
|--------|-------|-------|
| nycourts_ad2 | 156 | Appellate Div. 2 (largest source) |
| nycourts_ad4 | 103 | Appellate Div. 4 |
| nycourts_direct | 57 | Direct nycourts.gov fetches |
| nycourts_ad3 | 45 | Appellate Div. 3 |
| nycourts_ad1 | 19 | Appellate Div. 1 |
| courtlistener_ny | 30 | CourtListener NY feeds |
| courtlistener_ca2 | 14 | CourtListener CA2 (adjacent) |
| nycourts_slipop | 14 | Slip opinion archive |

---

## Top 5 Newest HIGH-Tier Cases

1. **2026 NY Slip Op 02308** — _Yogesh v Long Island R.R._  
   Score: 70 | Ruling: Denied

2. **2026 NY Slip Op 01904** — _Matter of Tyeis A. (Thomas A.)_  
   Score: 70 | Ruling: Reversed

3. **2026 NY Slip Op 01700** — _Luca v Luca_  
   Score: 70 | Ruling: Reversed

4. **2026 NY Slip Op 01715** — _Schaefer v Thomas_  
   Score: 70 | Ruling: Denied

5. **2026 NY Slip Op 02045** — _Moreno v XL Ins. Am., Inc._  
   Score: 63 | Ruling: Affirmed

---

## Summary

- **New leads today**: 0 (all recent decisions already in queue)
- **Queue health**: ✓ Good — 438 cases with 149 HIGH-tier prospects
- **Next actions**:
  - [ ] Run `nycourts_scraper.py` on your Mac for AD1–4
  - [x] Wave 2 outreach sent April 16 (6 cold emails via Zoho)
  - [ ] Wave 2 follow-up window opens April 23

---

**Report generated**: 2026-04-16 18:46  
**Raw data**: `daily_pull_report_20260416.json`
