#!/usr/bin/env python3
"""
CourtReady — NY Courts Direct Scraper

Pull decisions directly from nycourts.gov (the source of truth).
Run this LOCALLY on your Mac — nycourts.gov blocks cloud/datacenter IPs.

Usage:
  python3 nycourts_scraper.py index                     # scrape AD1 index, list all cases
  python3 nycourts_scraper.py index --dept 2             # AD2 index
  python3 nycourts_scraper.py pull                       # pull full text for all AD1 decisions
  python3 nycourts_scraper.py pull --dept 1 --append analyzed_cases.json
  python3 nycourts_scraper.py urls urls.txt              # pull decisions from a file of URLs
  python3 nycourts_scraper.py urls urls.txt --append analyzed_cases.json
"""

import json
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

import requests

PIPELINE = Path(__file__).parent

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# AD index pages by department
INDEX_URLS = {
    1: "https://www.nycourts.gov/reporter/current/index/aidxtable_1.shtml",
    2: "https://www.nycourts.gov/reporter/current/index/aidxtable_2.shtml",
    3: "https://www.nycourts.gov/reporter/current/index/aidxtable_3.shtml",
    4: "https://www.nycourts.gov/reporter/current/index/aidxtable_4.shtml",
}

CRIMINAL_PREFIXES = ("people v.", "people v ", "people ex rel.")


# ── HTML parsing helpers ─────────────────────────────────────────────

class _TextExtractor(HTMLParser):
    """Strip HTML tags, return plain text."""
    def __init__(self):
        super().__init__()
        self._parts = []
        self._skip = False
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip = True
    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = False
    def handle_data(self, d):
        if not self._skip:
            self._parts.append(d)
    def get_text(self):
        return " ".join(self._parts)


def html_to_text(html):
    p = _TextExtractor()
    p.feed(html)
    return p.get_text()


# ── Fetching ─────────────────────────────────────────────────────────

def fetch_page(url, retries=2):
    """Fetch a page from nycourts.gov with retry logic."""
    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            if resp.status_code == 200:
                return resp.text
            elif resp.status_code == 403:
                if attempt == 0:
                    print(f"  ⚠ 403 on first try, retrying...")
                    time.sleep(2)
                    continue
                print(f"  ✗ 403 Forbidden — nycourts.gov is blocking this request.")
                print(f"    If running from a cloud server, try running locally on your Mac.")
                return None
            else:
                print(f"  ✗ HTTP {resp.status_code} for {url}")
                return None
        except requests.exceptions.RequestException as e:
            print(f"  ✗ Error: {e}")
            if attempt < retries:
                time.sleep(2)
    return None


# ── Index scraping ───────────────────────────────────────────────────

def scrape_index(dept=1):
    """Scrape the AD index page and extract all case listings with URLs."""
    url = INDEX_URLS.get(dept)
    if not url:
        print(f"✗ Unknown department: {dept}")
        return []

    print(f"Fetching AD{dept} index: {url}")
    html = fetch_page(url)
    if not html:
        return []

    # Extract all slip opinion links
    # Pattern: href to 3dseries pages
    link_pattern = re.compile(
        r'href=["\']([^"\']*3dseries/\d{4}/\d{4}_\d+\.shtml)["\']',
        re.IGNORECASE,
    )
    # Also extract case names near links
    # The index pages typically have: <a href="...">Case Name</a> ... Slip Op number
    entry_pattern = re.compile(
        r'<a[^>]*href=["\']([^"\']*3dseries/(\d{4})/\d{4}_(\d+)\.shtml)["\'][^>]*>([^<]+)</a>',
        re.IGNORECASE,
    )

    cases = []
    seen = set()
    for match in entry_pattern.finditer(html):
        rel_url, year, slip_num, case_name = match.groups()
        case_name = case_name.strip()
        citation = f"{year} NY Slip Op {slip_num}"

        if slip_num in seen:
            continue
        seen.add(slip_num)

        # Build full URL
        if rel_url.startswith("http"):
            full_url = rel_url
        else:
            full_url = f"https://www.nycourts.gov{rel_url}" if rel_url.startswith("/") else f"https://www.nycourts.gov/reporter/current/{rel_url}"

        cases.append({
            "case_name": case_name.replace("&amp;", "&"),
            "citation": citation,
            "slip_op_num": slip_num,
            "url": full_url,
            "dept": dept,
        })

    # If regex didn't find named links, fall back to just extracting URLs
    if not cases:
        print("  Trying fallback URL extraction...")
        for match in link_pattern.finditer(html):
            rel_url = match.group(1)
            slip_match = re.search(r'(\d{4})_(\d+)', rel_url)
            if slip_match:
                year, slip_num = slip_match.groups()
                if slip_num not in seen:
                    seen.add(slip_num)
                    full_url = f"https://www.nycourts.gov{rel_url}" if rel_url.startswith("/") else rel_url
                    cases.append({
                        "case_name": "",
                        "citation": f"{year} NY Slip Op {slip_num}",
                        "slip_op_num": slip_num,
                        "url": full_url,
                        "dept": dept,
                    })

    print(f"  Found {len(cases)} cases on AD{dept} index\n")
    return cases


# ── Decision text extraction ─────────────────────────────────────────

def extract_decision(html):
    """Extract structured data from a nycourts.gov decision page."""
    text = html_to_text(html)

    # Case name — usually the first bold/heading text
    name_match = re.search(r'(?:<h\d[^>]*>|<b>|<strong>)\s*([^<]+(?:v\.?\s+[^<]+))', html, re.IGNORECASE)
    case_name = name_match.group(1).strip() if name_match else ""

    # Citation
    cite_match = re.search(r'(\d{4}\s+NY\s+Slip\s+Op\s+\d+)', text)
    citation = cite_match.group(1) if cite_match else ""

    # Court
    court = ""
    if "first department" in text.lower():
        court = "Appellate Division, First Department"
    elif "second department" in text.lower():
        court = "Appellate Division, Second Department"
    elif "third department" in text.lower():
        court = "Appellate Division, Third Department"
    elif "fourth department" in text.lower():
        court = "Appellate Division, Fourth Department"

    # Ruling type
    text_lower = text.lower()
    if "reversed" in text_lower:
        ruling = "reversed"
    elif "vacated" in text_lower:
        ruling = "vacated"
    elif "modified" in text_lower:
        ruling = "modified"
    elif "remanded" in text_lower:
        ruling = "remanded"
    elif "affirmed" in text_lower:
        ruling = "affirmed"
    elif "dismissed" in text_lower:
        ruling = "dismissed"
    elif "denied" in text_lower:
        ruling = "denied"
    else:
        ruling = "decided"

    # Date
    date_match = re.search(r'(?:decided|dated|filed)\s+(\w+\s+\d{1,2},\s+\d{4})', text, re.IGNORECASE)
    date_filed = date_match.group(1) if date_match else ""

    # Index number
    idx_match = re.search(r'Index\s+No\.?\s*([\d/]+(?:,\s*[\d/]+)*)', text, re.IGNORECASE)
    index_no = idx_match.group(1) if idx_match else ""

    return {
        "case_name": case_name,
        "citation": citation,
        "court": court,
        "ruling_type": ruling,
        "date_filed": date_filed,
        "index_no": index_no,
        "full_text": text,
    }


# ── Scoring (same logic as courtlistener.py) ─────────────────────────

SIGNAL_KEYWORDS = [
    "summary judgment", "motion to dismiss", "CPLR 2221", "CPLR 3211",
    "CPLR 5015", "reversed", "modified", "denied", "reinstated", "vacated",
]

HIGH_VALUE_KEYWORDS = [
    "construction", "labor law", "insurance", "mortgage", "foreclosure",
    "summary judgment", "contract", "breach", "real estate", "llc", "corp",
    "indemnity", "negligence", "premises liability", "personal injury",
    "landlord", "tenant", "lease", "malpractice",
]


def score_decision(info):
    """Score a parsed decision for litigation lead potential."""
    combined = (info.get("full_text", "") + " " + info.get("case_name", "")).lower()
    score = 50

    ruling = info.get("ruling_type", "")
    ruling_scores = {
        "reversed": 20, "vacated": 18, "modified": 15,
        "remanded": 12, "denied": 8, "affirmed": 5, "dismissed": 3,
    }
    score += ruling_scores.get(ruling, 0)

    for kw in HIGH_VALUE_KEYWORDS:
        if kw in combined:
            score += 8
            break

    # Extra boost for multiple high-value signals
    signal_count = sum(1 for kw in SIGNAL_KEYWORDS if kw in combined)
    score += min(signal_count * 3, 12)

    return min(score, 95)


def to_lead(info, url="", slip_op_num=""):
    """Convert parsed decision info to a pipeline lead."""
    score = score_decision(info)
    tier = "HIGH" if score >= 70 else "MEDIUM" if score >= 50 else "LOW"

    ruling = info.get("ruling_type", "decided")
    if ruling in ("reversed", "modified", "vacated"):
        hooks = ["reargument under CPLR 2221(d)", "appeal to Court of Appeals under CPLR 5601"]
    elif ruling == "affirmed":
        hooks = ["reargument under CPLR 2221(d)", "appeal to Court of Appeals under CPLR 5601"]
    else:
        hooks = ["reargument under CPLR 2221(d)"]

    return {
        "source":           "nycourts_direct",
        "case_name":        info.get("case_name", ""),
        "caption":          info.get("case_name", ""),
        "citation":         info.get("citation", ""),
        "slip_op_num":      slip_op_num,
        "index_no":         info.get("index_no", ""),
        "court":            info.get("court", "NY Appellate Division"),
        "court_id":         "nyappdiv",
        "decision_date":    info.get("date_filed", ""),
        "ruling_type":      ruling,
        "decision_type":    ruling,
        "score":            score,
        "priority_score":   score,
        "tier":             tier,
        "procedural_hooks": hooks,
        "timing_note": (
            "Under CPLR 2221(d), the reargument window runs from service of the order "
            "with notice of entry (typically 30 days). If notice of entry has not been "
            "served, the clock has not started."
        ),
        "snippet":          info.get("full_text", "")[:300],
        "opinion_text":     info.get("full_text", "")[:2000],
        "url":              url,
        "attorney_name":    "",
        "attorney_email":   "",
        "email":            "",
        "needs_enrichment": True,
    }


# ── Merge (shared with courtlistener.py) ─────────────────────────────

def merge_into_queue(leads, output_path):
    existing = []
    path = Path(output_path)
    if path.exists():
        with open(path) as f:
            existing = json.load(f)
        existing_names = {c.get("case_name", "").lower() for c in existing}
        existing_cites = {c.get("citation", "").lower() for c in existing if c.get("citation")}
    else:
        existing_names = set()
        existing_cites = set()

    new_leads = [
        l for l in leads
        if l["case_name"].lower() not in existing_names
        and (not l.get("citation") or l["citation"].lower() not in existing_cites)
    ]
    merged = existing + new_leads
    merged.sort(key=lambda x: x.get("score", 0), reverse=True)

    with open(path, "w") as f:
        json.dump(merged, f, indent=2)

    print(f"\n✓ Added {len(new_leads)} new leads → {output_path} ({len(merged)} total)")


# ── Commands ─────────────────────────────────────────────────────────

def cmd_index(dept=1):
    """Scrape the index and print all cases."""
    cases = scrape_index(dept)
    civil = [c for c in cases if not c["case_name"].lower().startswith(CRIMINAL_PREFIXES)]
    criminal = len(cases) - len(civil)

    print(f"Civil cases: {len(civil)}  (filtered {criminal} criminal)\n")
    for c in civil:
        print(f"  {c['citation']}  {c['case_name']}")
        print(f"    {c['url']}")
    return civil


def cmd_pull(dept=1, append_path=None):
    """Scrape index, then pull full text of each civil decision."""
    cases = scrape_index(dept)
    civil = [c for c in cases if not c["case_name"].lower().startswith(CRIMINAL_PREFIXES)]
    criminal = len(cases) - len(civil)

    print(f"Civil cases: {len(civil)}  (filtered {criminal} criminal)")
    print(f"Pulling full decisions...\n")

    leads = []
    for i, c in enumerate(civil):
        print(f"  [{i+1}/{len(civil)}] {c['case_name'][:55]}...", end=" ", flush=True)
        html = fetch_page(c["url"])
        if html:
            info = extract_decision(html)
            # Use index case name if extraction missed it
            if not info["case_name"]:
                info["case_name"] = c["case_name"]
            if not info["citation"]:
                info["citation"] = c["citation"]

            lead = to_lead(info, url=c["url"], slip_op_num=c["slip_op_num"])
            if lead["tier"] != "LOW":
                leads.append(lead)
                print(f"[{lead['tier']}] {lead['ruling_type']} (score {lead['score']})")
            else:
                print(f"[LOW] skipped")
        else:
            print("(failed)")
        time.sleep(1)  # Be respectful

    leads.sort(key=lambda x: x["score"], reverse=True)
    print(f"\nScored: {len(leads)} MEDIUM/HIGH leads from {len(civil)} civil decisions")

    if append_path:
        merge_into_queue(leads, append_path)
    else:
        out = PIPELINE / f"nycourts_ad{dept}_leads.json"
        with open(out, "w") as f:
            json.dump(leads, f, indent=2)
        print(f"✓ Wrote {len(leads)} leads → {out}")

    return leads


def cmd_urls(url_file, append_path=None):
    """Pull decisions from a file of nycourts.gov URLs."""
    with open(url_file) as f:
        urls = [
            line.strip() for line in f
            if "3dseries" in line and line.strip()
        ]

    print(f"Found {len(urls)} decision URLs in {url_file}\n")

    leads = []
    for i, url in enumerate(urls):
        slip_match = re.search(r'(\d{4})_(\d+)', url)
        slip_num = slip_match.group(2) if slip_match else ""

        print(f"  [{i+1}/{len(urls)}] Slip Op {slip_num}...", end=" ", flush=True)
        html = fetch_page(url)
        if html:
            info = extract_decision(html)
            if not info["citation"]:
                year = slip_match.group(1) if slip_match else "2026"
                info["citation"] = f"{year} NY Slip Op {slip_num}"

            # Skip criminal
            if info["case_name"].lower().startswith(CRIMINAL_PREFIXES):
                print(f"[CRIMINAL] {info['case_name'][:40]} — skipped")
                continue

            lead = to_lead(info, url=url, slip_op_num=slip_num)
            if lead["tier"] != "LOW":
                leads.append(lead)
                print(f"{lead['case_name'][:40]} [{lead['tier']}] {lead['ruling_type']}")
            else:
                print(f"{info['case_name'][:40]} [LOW] skipped")
        else:
            print("(failed)")
        time.sleep(1)

    leads.sort(key=lambda x: x["score"], reverse=True)
    print(f"\nScored: {len(leads)} MEDIUM/HIGH leads from {len(urls)} URLs")

    if append_path:
        merge_into_queue(leads, append_path)
    else:
        out = PIPELINE / "nycourts_url_leads.json"
        with open(out, "w") as f:
            json.dump(leads, f, indent=2)
        print(f"✓ Wrote {len(leads)} leads → {out}")

    return leads


# ── CLI ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]

    dept = 1
    if "--dept" in sys.argv:
        idx = sys.argv.index("--dept")
        dept = int(sys.argv[idx + 1]) if idx + 1 < len(sys.argv) else 1

    append_path = None
    if "--append" in sys.argv:
        idx = sys.argv.index("--append")
        append_path = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else "analyzed_cases.json"

    if cmd == "index":
        cmd_index(dept=dept)

    elif cmd == "pull":
        cmd_pull(dept=dept, append_path=append_path)

    elif cmd == "urls" and len(sys.argv) >= 3:
        cmd_urls(sys.argv[2], append_path=append_path)

    else:
        print(__doc__)
