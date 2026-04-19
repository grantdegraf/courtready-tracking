---
name: court-pull
description: >
  Pull and score new NY appellate court decisions for the CourtReady litigation lead pipeline.
  Combines three sources: CourtListener RSS feeds (no API needed), direct nycourts.gov browser
  scraping via Chrome, and manual slip opinion listing ingestion. Filters out criminal cases,
  scores civil decisions by ruling type and subject matter keywords, and merges into
  analyzed_cases.json. Use this skill whenever the user mentions: court decisions, new cases,
  NY appellate, slip opinions, CourtListener, nycourts, pull decisions, court pull, refresh
  leads, daily pull, case pipeline, or any reference to updating the CourtReady case queue.
  Also trigger when the user pastes raw case listing text containing "NY Slip Op" or
  "Index No." patterns.
---

# CourtReady Court Decision Pipeline

This skill pulls new NY appellate court decisions, scores them for litigation lead
potential, and merges them into the CourtReady pipeline at `analyzed_cases.json`.

## Pipeline Location

All scripts and data live in the user's pipeline folder. Key files:

- `courtlistener.py` — RSS feeds + CourtListener API + ingest command
- `nycourts_scraper.py` — Direct nycourts.gov scraper (local Mac only)
- `analyzed_cases.json` — The scored lead queue
- `courtlistener_config.json` — API token and cache

## Three Data Sources (in priority order)

### 1. CourtListener RSS (fast, no auth, daily workhorse)

Pull the ~20 most recent opinions from each NY court — no API token, no rate limits.
With `--full`, also fetches the complete decision text from `storage.courtlistener.com`
for better scoring and citation extraction.

```bash
python3 courtlistener.py rss --full --append analyzed_cases.json
```

Courts covered: `nyappdiv` (Appellate Division), `nyappterm` (Appellate Term),
`ny` (Court of Appeals).

Limitation: CourtListener lags nycourts.gov by days or weeks. RSS feeds only
contain ~20 most recent per court. Use sources 2 and 3 for fresher decisions.

### 2. Browser Batch Fetch (Chrome, gets freshest decisions)

When decisions are too new for CourtListener, use Claude in Chrome to fetch them
directly from nycourts.gov. The site blocks all automated requests (curl, Python
requests, even from the user's Mac), but browser-based `fetch()` works.

**Step-by-step workflow:**

1. Navigate to the AD index page in Chrome:
   - AD1: `https://www.nycourts.gov/reporter/current/index/aidxtable_1.shtml`
   - AD2: `https://www.nycourts.gov/reporter/current/index/aidxtable_2.shtml`
   - AD3/AD4: same pattern with `_3` and `_4`

2. Use `get_page_text` to extract the full case listing

3. Parse case names, slip op numbers, index numbers from the listing text

4. Run JavaScript in the browser tab to batch-fetch all decision URLs:
   ```javascript
   // Fetch decisions in batches of 5 with 1.5s delay between batches
   // Use DOMParser to extract text from each page
   // Store results in window._courtResults
   ```

5. Extract structured data (case name, ruling type, keywords, attorneys)
   from the fetched text using JavaScript in the browser

6. Save results to a JSON file and process with a Python scoring script

7. Merge scored leads into `analyzed_cases.json`

**Important:** nycourts.gov blocks ALL automated HTTP requests (403 Forbidden)
including curl, Python requests, and even requests with browser user-agents.
The ONLY way to fetch is through an actual browser session via Claude in Chrome.

### 3. Ingest Pasted Listings (manual, for quick adds)

When the user pastes raw text from the nycourts.gov index page, parse it and
add to the pipeline. The text contains case names, index numbers, and slip op
citations concatenated together.

```bash
# Save pasted text to a file, then:
python3 courtlistener.py ingest slipops.txt --append analyzed_cases.json
```

Or process inline: parse the text using regex to split on `\d{4}\s+NY\s+Slip\s+Op\s+\d+`
patterns, extract case names, and score them.

## Scoring Logic

Every decision gets a base score of 50, then adjustments:

**Ruling type bonuses:**
- Reversed: +20 (strongest signal — something changed)
- Vacated: +18
- Modified: +15
- Remanded: +12
- Denied: +8
- Affirmed: +5

**Subject matter keyword bonuses** (from full decision text):
- Labor Law, construction: +10-12
- Insurance, mortgage, foreclosure: +8
- Summary judgment, indemnity, malpractice: +6-7
- Contract, breach, real estate: +5-6
- Negligence, premises liability, personal injury: +4-5
- CPLR references: +3

**Tiers:** HIGH (70+), MEDIUM (50-69), LOW (<50, filtered out)

## Criminal Case Filter

Always filter out criminal cases before scoring. Criminal cases in NY start with:
- "People v."
- "People v "
- "People ex rel."

These are prosecutions, not civil litigation opportunities.

## Output Format

Each lead in `analyzed_cases.json` contains:

```json
{
  "source": "courtlistener_ny | nycourts_direct | nycourts_slipop",
  "case_name": "Smith v Jones LLC",
  "citation": "2026 NY Slip Op 02196",
  "court": "Appellate Division, First Department",
  "decision_date": "April 14, 2026",
  "ruling_type": "modified",
  "score": 85,
  "tier": "HIGH",
  "keywords": ["labor law", "summary judgment", "construction"],
  "procedural_hooks": ["reargument under CPLR 2221(d)"],
  "url": "https://...",
  "needs_enrichment": true
}
```

## Deduplication

Always deduplicate before merging. Check both `case_name` (lowercased) and
`citation` against existing entries in `analyzed_cases.json`.

## Daily Automated Run

The recommended daily workflow:

1. Pull CourtListener RSS with full text (catches decisions 1-2 weeks old)
2. If Chrome is available, check the nycourts.gov AD1 index for fresh decisions
3. Score all results, filter criminal, merge into pipeline
4. Report: how many new leads, how many HIGH/MEDIUM, top cases by score

For scheduled runs without Chrome access, RSS-only mode still works well
and catches everything once CourtListener indexes it.
