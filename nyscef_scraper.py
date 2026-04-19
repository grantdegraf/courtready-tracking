#!/usr/bin/env python3
"""
CourtReady — NYSCEF Trial-Court Lead Scraper
=============================================
Finds NY Supreme Court orders denying motions to reargue/renew (CPLR 2221),
which represent HIGH-value leads: the attorney just lost at trial level and
the appeal clock is running.

⚠  Run this script from your local machine — nycourts.gov / NYSCEF block
   data-center IPs. It will not work in cloud environments.

Search methods (tried in order):
  1. NYSCEF document search (POST form) — iapps.courts.state.ny.us
  2. CSV import — if NYSCEF exported a CSV manually
  3. Trellis API stub — add API key for programmatic NYSCEF access

Usage:
  python3 nyscef_scraper.py                          # last 7 days, default counties
  python3 nyscef_scraper.py --days 14                # look back further
  python3 nyscef_scraper.py --county "New York" --county "Kings"
  python3 nyscef_scraper.py --csv export.csv         # import from NYSCEF manual export
  python3 nyscef_scraper.py --trellis-key YOUR_KEY   # use Trellis API
  python3 nyscef_scraper.py --preview                # print, don't write file
  python3 nyscef_scraper.py --output nyscef_leads.json
  python3 nyscef_scraper.py --append analyzed_cases.json

Trellis API:
  Get access at: https://trellis.law/api — provides programmatic NYSCEF search.
  Once you have a key, pass it via --trellis-key or set TRELLIS_API_KEY env var.
  Trellis is the cleanest option for ongoing programmatic NYSCEF access.

Manual NYSCEF CSV export workflow:
  1. Go to https://iapps.courts.state.ny.us/nyscef/DocumentSearch
  2. Search: Doc Type = "Order", Keyword = "reargue denied", Date range = last 30 days
  3. Export results as CSV
  4. Run: python3 nyscef_scraper.py --csv path/to/export.csv
"""

import json
import sys
import csv
import time
import os
import argparse
import re
import requests
from pathlib import Path
from datetime import datetime, timedelta

PIPELINE = Path(__file__).parent

# NYSCEF public search
NYSCEF_HOME       = "https://iapps.courts.state.ny.us/nyscef"
NYSCEF_CASE_SRCH  = f"{NYSCEF_HOME}/CaseSearch"
NYSCEF_DOC_SRCH   = f"{NYSCEF_HOME}/DocumentSearch"

# Trellis API (stub — add key to activate)
TRELLIS_BASE      = "https://api.trellis.law/v1"
TRELLIS_SEARCH    = f"{TRELLIS_BASE}/cases/search"

# County codes for NYSCEF form
COUNTY_MAP = {
    "New York":    "60",   # Manhattan
    "Kings":       "24",   # Brooklyn
    "Bronx":       "3",
    "Queens":      "41",
    "Richmond":    "43",   # Staten Island
    "Nassau":      "29",
    "Suffolk":     "47",
    "Westchester": "55",
    "Erie":        "15",
    "Monroe":      "28",
    "Albany":      "1",
    "Onondaga":    "33",
    "Dutchess":    "13",
    "Orange":      "35",
    "Rockland":    "44",
}

DEFAULT_COUNTIES = ["New York", "Kings", "Queens", "Nassau", "Westchester"]

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": NYSCEF_HOME,
}

REARG_DENIAL_PATTERN = re.compile(
    r"motion\s+(to\s+reargue|for\s+reargument|to\s+reargue\s+and\s+renew|to\s+renew)"
    r"[\s\S]{0,100}"
    r"(is\s+denied|are\s+denied|hereby\s+denied)",
    re.IGNORECASE,
)


# ─── NYSCEF form search ───────────────────────────────────────────────────────

def _get_nyscef_session():
    """Establish a session with NYSCEF to get valid cookies/tokens."""
    s = requests.Session()
    s.headers.update(BROWSER_HEADERS)
    try:
        resp = s.get(NYSCEF_HOME, timeout=12)
        time.sleep(1)
        if resp.status_code == 200:
            return s
        else:
            print(f"  NYSCEF home returned {resp.status_code}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"  NYSCEF connection error: {e}")
        return None


def _parse_nyscef_results_html(html):
    """
    Parse NYSCEF search results table HTML.
    Returns list of raw dicts with case info.
    """
    rows = []
    # Find all <tr> blocks within results table
    table_match = re.search(
        r'<table[^>]*class="[^"]*result[^"]*"[^>]*>([\s\S]*?)</table>',
        html, re.IGNORECASE
    )
    if not table_match:
        # Try generic table
        table_match = re.search(r'<table[\s\S]*?</table>', html, re.IGNORECASE)

    if not table_match:
        return rows

    table_html = table_match.group(0)
    tr_blocks = re.findall(r'<tr[^>]*>([\s\S]*?)</tr>', table_html, re.IGNORECASE)

    for tr in tr_blocks[1:]:  # Skip header row
        cells = re.findall(r'<td[^>]*>([\s\S]*?)</td>', tr, re.IGNORECASE)
        # Strip HTML tags from cells
        clean = [re.sub(r'<[^>]+>', '', c).strip() for c in cells]
        if len(clean) >= 2 and any(clean):
            rows.append(clean)

    return rows


def search_nyscef(days=7, counties=None):
    """
    Search NYSCEF for recently denied motions to reargue.
    Must be run from a local machine (data-center IPs are blocked).
    Returns list of raw result dicts.
    """
    if counties is None:
        counties = DEFAULT_COUNTIES

    since = (datetime.now() - timedelta(days=days)).strftime("%m/%d/%Y")
    until = datetime.now().strftime("%m/%d/%Y")

    print("Connecting to NYSCEF...")
    session = _get_nyscef_session()
    if session is None:
        print("  ✗ Could not establish NYSCEF session.")
        print("  → Make sure you're running this from your local machine, not a cloud environment.")
        return []

    all_results = []

    for county in counties:
        county_code = COUNTY_MAP.get(county, county)
        print(f"  Searching {county} County ({county_code})...")

        # Document search POST payload
        # Field names from NYSCEF DocumentSearch form (verified 2026)
        payload = {
            "txtCountyId":    county_code,
            "txtDocType":     "OR",        # OR = Order
            "txtFiledFrom":   since,
            "txtFiledTo":     until,
            "txtKeyword":     "reargue denied",
            "radioSearchBy":  "D",         # D = Document text
            "submit":         "Search",
        }

        try:
            resp = session.post(NYSCEF_DOC_SRCH, data=payload, timeout=15)
            time.sleep(1.5)

            if resp.status_code == 200:
                rows = _parse_nyscef_results_html(resp.text)
                print(f"    Found {len(rows)} results")
                for row in rows[:25]:
                    all_results.append({
                        "_source": "nyscef_post",
                        "_county": county,
                        "index_number": row[0] if len(row) > 0 else "",
                        "case_name":    row[1] if len(row) > 1 else "",
                        "doc_type":     row[2] if len(row) > 2 else "Order",
                        "filed_date":   row[3] if len(row) > 3 else "",
                        "attorney":     row[4] if len(row) > 4 else "",
                    })
            elif resp.status_code == 403:
                print(f"    ✗ 403 Forbidden — NYSCEF is blocking this IP.")
                print(f"    → Run from your local machine or use --csv / --trellis-key")
                break
            else:
                print(f"    HTTP {resp.status_code}")

        except requests.exceptions.RequestException as e:
            print(f"    Request error: {e}")
            continue

    return all_results


# ─── CSV import ───────────────────────────────────────────────────────────────

def import_from_csv(csv_path):
    """
    Import NYSCEF search results from a manually exported CSV.

    Expected columns (NYSCEF default export format):
      Index Number, Case Caption, Court, County, Date Filed, Document Type, Attorney

    To export: NYSCEF Document Search → Run search → "Export to CSV" button
    """
    path = Path(csv_path)
    if not path.exists():
        print(f"✗ CSV file not found: {csv_path}")
        return []

    results = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Normalize column names (NYSCEF exports vary slightly)
            normalized = {}
            for k, v in row.items():
                key = k.strip().lower().replace(" ", "_")
                normalized[key] = (v or "").strip()

            results.append({
                "_source": "nyscef_csv",
                "_county": normalized.get("county", ""),
                "index_number": normalized.get("index_number", normalized.get("index_no", "")),
                "case_name":    normalized.get("case_caption", normalized.get("caption", "")),
                "doc_type":     normalized.get("document_type", "Order"),
                "filed_date":   normalized.get("date_filed", normalized.get("filed_date", "")),
                "attorney":     normalized.get("attorney", ""),
                "court":        normalized.get("court", "Supreme Court"),
            })

    print(f"Imported {len(results)} rows from {csv_path}")
    return results


# ─── Trellis API ──────────────────────────────────────────────────────────────

def search_trellis(api_key, days=7, counties=None, doc_type="Order", keyword="reargue denied"):
    """
    Search NYSCEF via Trellis API — clean programmatic access, no bot blocking.

    Requires a Trellis API key: https://trellis.law/api

    Returns list of raw result dicts compatible with normalize_lead().
    """
    if counties is None:
        counties = DEFAULT_COUNTIES

    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    results = []

    for county in counties:
        print(f"  Trellis: {county} County...")
        payload = {
            "state":      "NY",
            "county":     county,
            "doc_type":   doc_type,
            "keyword":    keyword,
            "filed_after": since,
            "page_size":  25,
        }

        try:
            resp = requests.post(TRELLIS_SEARCH, headers=headers, json=payload, timeout=15)
            time.sleep(1)

            if resp.status_code == 401:
                print("  ✗ Trellis: Invalid API key")
                return []
            elif resp.status_code == 402:
                print("  ✗ Trellis: Plan does not include this feature")
                return []

            resp.raise_for_status()
            data = resp.json()
            cases = data.get("results", data.get("cases", []))
            print(f"    {len(cases)} results")

            for c in cases:
                results.append({
                    "_source":     "trellis",
                    "_county":     county,
                    "index_number": c.get("index_number", ""),
                    "case_name":   c.get("case_name", c.get("caption", "")),
                    "doc_type":    c.get("doc_type", "Order"),
                    "filed_date":  c.get("date_filed", c.get("filed_date", "")),
                    "attorney":    c.get("attorney_name", ""),
                    "attorney_email": c.get("attorney_email", ""),
                    "snippet":     c.get("text_snippet", ""),
                })

        except requests.exceptions.RequestException as e:
            print(f"    Trellis error: {e}")
            continue

    return results


# ─── Scoring ──────────────────────────────────────────────────────────────────

def score_nyscef_lead(raw):
    """Score a raw result. Returns (score, tier, ruling_type, hooks)."""
    case_name = (raw.get("case_name") or "").lower()
    county    = raw.get("_county", "")
    snippet   = (raw.get("snippet") or "").lower()
    combined  = case_name + " " + snippet

    score = 50  # base — pre-filtered for reargument denials

    # NYC commercial counties → bigger stakes
    if county in ("New York", "Kings", "Nassau", "Westchester"):
        score += 8

    # Commercial/business case signals
    biz_kw = ["llc", "corp", "inc", "ltd", "lp", "contract", "breach", "commercial",
               "construction", "real estate", "bank", "mortgage", "insurance"]
    for kw in biz_kw:
        if kw in combined:
            score += 6
            break

    # Personal injury / employment — still worth pursuing
    pi_kw = ["negligence", "injury", "discrimination", "assault", "wrongful termination"]
    for kw in pi_kw:
        if kw in combined:
            score += 4
            break

    tier  = "HIGH" if score >= 70 else "MEDIUM" if score >= 50 else "LOW"
    hooks = [
        "notice of appeal under CPLR 5513 (30 days from service of order with notice of entry)",
        "CPLR 2221(e) motion to renew if new facts available",
    ]

    return min(score, 90), tier, "reargument_denied", hooks


def normalize_lead(raw):
    """Normalize raw NYSCEF result to analyzed_cases.json format."""
    score, tier, ruling_type, hooks = score_nyscef_lead(raw)

    if tier == "LOW":
        return None

    county    = raw.get("_county", "")
    case_name = (raw.get("case_name") or raw.get("caption") or "Unknown").strip()
    if not case_name or case_name == "Unknown":
        return None  # Skip blank rows

    index_no  = raw.get("index_number", "")
    filed     = raw.get("filed_date", "")
    attorney  = raw.get("attorney", "")
    atty_email = raw.get("attorney_email", "")

    nyscef_url = ""
    if index_no:
        nyscef_url = (
            f"https://iapps.courts.state.ny.us/nyscef/CaseSearch"
            f"?IndexNo={index_no.replace('/', '%2F')}"
        )

    return {
        "source":          "nyscef",
        "case_name":       case_name,
        "caption":         case_name,
        "court":           f"Supreme Court, {county} County",
        "court_id":        "ny_supreme",
        "index_number":    index_no,
        "decision_date":   filed,
        "ruling_type":     ruling_type,
        "decision_type":   ruling_type,
        "score":           score,
        "priority_score":  score,
        "tier":            tier,
        "procedural_hooks": hooks,
        "timing_note": (
            "Under CPLR 5513, the appeal window runs from service of the order with notice of entry "
            "(30 days for most orders). If notice of entry has not been served, the clock has not started."
        ),
        "url":             nyscef_url,
        "snippet":         raw.get("snippet", ""),
        "attorney_name":   attorney,
        "attorney_email":  atty_email,
        "email":           atty_email,
        "needs_enrichment": not bool(atty_email),
        "_county":         county,
        "_source":         raw.get("_source", "nyscef"),
    }


# ─── Output ───────────────────────────────────────────────────────────────────

def print_leads(leads):
    if not leads:
        print("No MEDIUM/HIGH leads found.")
        return

    print(f"\n{'='*70}")
    print(f"NYSCEF Leads — {len(leads)} MEDIUM/HIGH (denied reargument / trial court)")
    print(f"{'='*70}\n")

    for i, lead in enumerate(leads, 1):
        src = lead.get("_source", "")
        print(f"[{i:02d}] {lead['tier']:6s} | Score: {lead['score']:3d} | {lead['_county']} [{src}]")
        print(f"     Case:  {lead['case_name']}")
        if lead.get("index_number"):
            print(f"     Index: {lead['index_number']}")
        if lead.get("attorney_name"):
            print(f"     Atty:  {lead['attorney_name']}", end="")
            if lead.get("attorney_email"):
                print(f" <{lead['attorney_email']}>", end="")
            print()
        print(f"     Hook:  {lead['procedural_hooks'][0][:80]}")
        print()


def merge_into_queue(leads, output_path):
    existing = []
    path = Path(output_path)
    if path.exists():
        with open(path) as f:
            existing = json.load(f)
        existing_names = {c.get("case_name", "").lower() for c in existing}
    else:
        existing_names = set()

    new_leads = [l for l in leads if l["case_name"].lower() not in existing_names]
    merged = existing + new_leads
    merged.sort(key=lambda x: x.get("score", 0), reverse=True)

    with open(path, "w") as f:
        json.dump(merged, f, indent=2)

    print(f"✓ Added {len(new_leads)} new NYSCEF leads → {output_path} ({len(merged)} total)")


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="CourtReady — NYSCEF denied-reargument lead scraper",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--county", action="append", dest="counties",
                        help="County name (repeatable). Default: 5 major counties.")
    parser.add_argument("--all-counties", action="store_true",
                        help="Search all 14 eFiled counties")
    parser.add_argument("--csv",
                        help="Import from NYSCEF manually exported CSV instead of scraping")
    parser.add_argument("--trellis-key",
                        default=os.environ.get("TRELLIS_API_KEY"),
                        help="Trellis API key (or set TRELLIS_API_KEY env var)")
    parser.add_argument("--output",
                        help="Write leads to this JSON file")
    parser.add_argument("--append",
                        help="Append to existing analyzed_cases.json (deduplicates)")
    parser.add_argument("--preview", action="store_true",
                        help="Print results only, no file write")
    args = parser.parse_args()

    counties = list(COUNTY_MAP.keys()) if args.all_counties else (args.counties or DEFAULT_COUNTIES)

    print(f"NYSCEF scraper — {args.days} days, {len(counties)} counties\n")

    raw_results = []

    # Method 1: CSV import (most reliable if exported manually)
    if args.csv:
        raw_results = import_from_csv(args.csv)

    # Method 2: Trellis API
    elif args.trellis_key:
        print("Using Trellis API...")
        raw_results = search_trellis(args.trellis_key, days=args.days, counties=counties)

    # Method 3: Direct NYSCEF scrape (works from local IP, blocked in cloud)
    else:
        raw_results = search_nyscef(days=args.days, counties=counties)

        if not raw_results:
            print("\n⚠  NYSCEF scrape returned no results.")
            print("   Options:")
            print("   1. Run from your local machine (not a cloud/VPN IP)")
            print("   2. Export CSV from NYSCEF manually → python3 nyscef_scraper.py --csv file.csv")
            print("      URL: https://iapps.courts.state.ny.us/nyscef/DocumentSearch")
            print("      Doc Type: Order | Keyword: reargue denied | Date range: last 30 days")
            print("   3. Get Trellis API access → https://trellis.law/api")
            print("      Then: python3 nyscef_scraper.py --trellis-key YOUR_KEY")
            sys.exit(0)

    if not raw_results:
        print("No raw results to process.")
        return

    # Score and normalize
    leads = [n for n in (normalize_lead(r) for r in raw_results) if n]
    leads.sort(key=lambda x: x["score"], reverse=True)
    print(f"\nMEDIUM/HIGH leads after scoring: {len(leads)}")

    print_leads(leads)

    if not leads or args.preview:
        return

    if args.append:
        merge_into_queue(leads, args.append)
    elif args.output:
        path = Path(args.output)
        with open(path, "w") as f:
            json.dump(leads, f, indent=2)
        print(f"✓ Wrote {len(leads)} leads → {path}")
    else:
        out = PIPELINE / "nyscef_leads.json"
        with open(out, "w") as f:
            json.dump(leads, f, indent=2)
        print(f"✓ Wrote {len(leads)} leads → {out}")
        print(f"\nNext: python3 outreach_generator.py --input {out} --output send_queue_trial.json")


if __name__ == "__main__":
    main()
