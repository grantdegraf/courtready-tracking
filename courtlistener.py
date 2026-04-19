#!/usr/bin/env python3
"""
CourtReady — CourtListener Integration

Search for new NY appellate decisions and set up keyword alerts.
Uses CourtListener REST API v4.

Usage:
  python3 courtlistener.py rss                         # pull latest via RSS (no API token needed)
  python3 courtlistener.py rss --full                   # also fetch full decision text + citations
  python3 courtlistener.py rss --full --append analyzed_cases.json
  python3 courtlistener.py ingest slipops.txt          # ingest pasted NY slip op listings
  python3 courtlistener.py ingest slipops.txt --append analyzed_cases.json
  python3 courtlistener.py search                      # search recent NY decisions (uses API)
  python3 courtlistener.py search --days 3             # last 3 days
  python3 courtlistener.py alerts list                 # list existing alerts
  python3 courtlistener.py alerts create "query"       # create new alert
  python3 courtlistener.py token <your-api-token>      # save API token

CourtListener API docs: https://www.courtlistener.com/help/api/rest/
Rate limit: Be conservative — max 5 requests/minute, cache results.
"""

import json
import re
import sys
import time
import xml.etree.ElementTree as ET
import requests
from pathlib import Path
from datetime import datetime, timedelta
from html.parser import HTMLParser

PIPELINE = Path(__file__).parent
CONFIG_PATH = PIPELINE / "courtlistener_config.json"

# NY Appellate court IDs on CourtListener (verified April 2026)
NY_COURTS = [
    "nyappdiv",         # NY Appellate Division (all departments — use this)
    "nyappterm",        # NY Appellate Term
    "ny",               # NY Court of Appeals
]

# Signal keywords for litigation opportunities
SIGNAL_KEYWORDS = [
    "summary judgment",
    "motion to dismiss",
    "CPLR 2221",
    "CPLR 3211",
    "CPLR 5015",
    "reversed",
    "modified",
    "denied",
    "reinstated",
    "vacated",
]

def load_config():
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            return json.load(f)
    return {"token": None, "last_search": None, "cached_results": []}

def save_config(cfg):
    with open(CONFIG_PATH, "w") as f:
        json.dump(cfg, f, indent=2)

def get_headers(cfg):
    if not cfg.get("token"):
        print("✗ No API token set. Run: python3 courtlistener.py token <your-token>")
        print("  Get a token at: https://www.courtlistener.com/help/api/rest/")
        sys.exit(1)
    return {"Authorization": f"Token {cfg['token']}"}

def search_opinions(days=7, keywords=None, max_results=25):
    """Search CourtListener for recent NY appellate opinions.

    Note: CourtListener's keyword/full-text search on NY state opinions returns
    sparse results because most opinion text isn't indexed. We pull all recent
    opinions by court and score them locally instead.
    """
    cfg = load_config()
    headers = get_headers(cfg)

    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

    # No keyword filter — pull by court + date and score locally.
    # Keyword search against state court opinions returns near-zero results
    # because CourtListener doesn't index the full text of most state opinions.
    params = {
        "type": "o",
        "filed_after": since,
        "court": ",".join(NY_COURTS),
        "order_by": "dateFiled desc",
        "page_size": min(max_results, 20),
    }

    print(f"Searching CourtListener: NY appellate opinions since {since}")
    print(f"Courts: {', '.join(NY_COURTS)}")
    print()

    try:
        resp = requests.get(
            "https://www.courtlistener.com/api/rest/v4/search/",
            headers=headers,
            params=params,
            timeout=30,
        )
        time.sleep(2)  # Rate limiting: be conservative

        if resp.status_code == 401:
            print("✗ Authentication failed. Check your API token.")
            return []
        elif resp.status_code == 429:
            print("✗ Rate limited. Wait and try again.")
            return []

        resp.raise_for_status()
        data = resp.json()

        results = data.get("results", [])
        total = data.get("count", 0)

        print(f"Found {total} results (showing {len(results)})\n")
        
        for i, r in enumerate(results):
            case_name = r.get("caseName", "Unknown")
            court = r.get("court", "")
            date_filed = r.get("dateFiled", "")
            url = f"https://www.courtlistener.com{r.get('absolute_url', '')}"
            snippet = r.get("snippet", "")[:150]
            
            print(f"  {i+1}. {case_name}")
            print(f"     Court: {court} | Filed: {date_filed}")
            print(f"     URL: {url}")
            if snippet:
                print(f"     Snippet: {snippet}...")
            print()
        
        # Cache results
        cfg["last_search"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        cfg["cached_results"] = results[:max_results]
        save_config(cfg)

        # Save raw results
        with open(PIPELINE / "courtlistener_results.json", "w") as f:
            json.dump(results, f, indent=2)

        return results

    except requests.exceptions.RequestException as e:
        print(f"✗ API error: {e}")
        return []


# ── RSS feed pulling (no API token, no rate limit) ──────────────────

class _HTMLStripper(HTMLParser):
    """Minimal HTML→text converter."""
    def __init__(self):
        super().__init__()
        self._parts = []
    def handle_data(self, d):
        self._parts.append(d)
    def get_text(self):
        return " ".join(self._parts)

def _html_to_text(html):
    s = _HTMLStripper()
    s.feed(html)
    return s.get_text()

def fetch_opinion_text(url):
    """Fetch full opinion HTML from CourtListener storage and return plain text.

    These storage.courtlistener.com URLs are public — no auth, no rate limit.
    """
    try:
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        return _html_to_text(resp.text)
    except requests.exceptions.RequestException:
        return ""

ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}

RSS_FEEDS = {
    "nyappdiv":  "https://www.courtlistener.com/feed/court/nyappdiv/",
    "nyappterm": "https://www.courtlistener.com/feed/court/nyappterm/",
    "ny":        "https://www.courtlistener.com/feed/court/ny/",
}

def pull_rss(days=None):
    """Pull recent NY opinions from CourtListener RSS/Atom feeds.

    No API token required. Returns results in the same shape as
    search_opinions() so score_and_normalize() works on either.
    """
    cutoff = None
    if days:
        cutoff = datetime.now() - timedelta(days=days)

    all_results = []

    for court_id, url in RSS_FEEDS.items():
        print(f"Pulling RSS: {court_id} → {url}")
        try:
            resp = requests.get(url, timeout=15)
            resp.raise_for_status()
        except requests.exceptions.RequestException as e:
            print(f"  ✗ Failed: {e}")
            continue

        root = ET.fromstring(resp.text)
        entries = root.findall("atom:entry", ATOM_NS)
        count = 0

        for entry in entries:
            title = entry.findtext("atom:title", "", ATOM_NS)
            link_el = entry.find("atom:link", ATOM_NS)
            link = link_el.get("href", "") if link_el is not None else ""
            published = entry.findtext("atom:published", "", ATOM_NS)
            summary = entry.findtext("atom:summary", "", ATOM_NS)
            author = entry.findtext("atom:author/atom:name", "", ATOM_NS)

            # Grab enclosure URL (full opinion HTML, no auth needed)
            enc_el = entry.find("atom:link[@rel='enclosure']", ATOM_NS)
            enclosure = enc_el.get("href", "") if enc_el is not None else ""

            # Parse date and apply cutoff
            date_filed = published[:10] if published else ""
            if cutoff and date_filed:
                try:
                    filed_dt = datetime.strptime(date_filed, "%Y-%m-%d")
                    if filed_dt < cutoff:
                        continue
                except ValueError:
                    pass

            # Normalize to same shape as search API results
            all_results.append({
                "caseName":     title,
                "court":        author or court_id,
                "court_id":     court_id,
                "dateFiled":    date_filed,
                "absolute_url": link.replace("https://www.courtlistener.com", ""),
                "snippet":      summary,
                "opinion_html_url": enclosure,
            })
            count += 1

        print(f"  ✓ {count} opinions")

    print(f"\nTotal from RSS: {len(all_results)} opinions\n")

    # Cache raw results
    with open(PIPELINE / "courtlistener_results.json", "w") as f:
        json.dump(all_results, f, indent=2)

    return all_results


def score_and_normalize(results, fetch_full_text=False):
    """Score raw CourtListener NY results and normalize to analyzed_cases.json format.

    If fetch_full_text=True and opinion_html_url is present, fetches the full
    decision text from CourtListener storage (public, no auth) for better scoring.
    """
    # Filter out criminal cases
    CRIMINAL_PREFIXES = ("people v.", "people v ", "people ex rel.")
    civil = [r for r in results if not r.get("caseName", "").lower().startswith(CRIMINAL_PREFIXES)]
    skipped = len(results) - len(civil)
    if skipped:
        print(f"Filtered out {skipped} criminal cases (People v. ...)")

    leads = []
    for i, r in enumerate(civil):
        case_name = r.get("caseName", "")
        snippet   = (r.get("snippet") or "").lower()
        date_filed = r.get("dateFiled", "")
        url = f"https://www.courtlistener.com{r.get('absolute_url', '')}"

        # Fetch full opinion text if available
        opinion_text = ""
        html_url = r.get("opinion_html_url", "")
        if fetch_full_text and html_url:
            print(f"  Fetching [{i+1}/{len(civil)}] {case_name[:50]}...", end=" ", flush=True)
            opinion_text = fetch_opinion_text(html_url)
            print(f"({len(opinion_text)} chars)" if opinion_text else "(failed)")
            time.sleep(0.5)  # gentle pacing

        # Use full text for scoring when available, fall back to snippet
        combined = (opinion_text or snippet).lower() + " " + case_name.lower()

        score = 50  # floor for NY appellate opinions

        # Ruling type
        if "reversed" in combined:
            ruling_type = "reversed"; score += 20
        elif "vacated" in combined:
            ruling_type = "vacated";  score += 18
        elif "modified" in combined:
            ruling_type = "modified"; score += 15
        elif "remanded" in combined:
            ruling_type = "remanded"; score += 12
        elif "affirmed" in combined:
            ruling_type = "affirmed"; score += 5
        elif "denied" in combined:
            ruling_type = "denied";   score += 8
        else:
            ruling_type = "decided";  score += 0

        # Subject matter boosts
        high_kw = ["construction", "labor law", "insurance", "mortgage", "foreclosure",
                   "summary judgment", "contract", "breach", "real estate", "llc", "corp"]
        for kw in high_kw:
            if kw in combined:
                score += 8; break

        tier = "HIGH" if score >= 70 else "MEDIUM" if score >= 50 else "LOW"
        if tier == "LOW":
            continue

        # NY-specific procedural hooks
        if ruling_type in ("reversed", "modified", "vacated"):
            hooks = ["reargument under CPLR 2221(d)", "appeal to Court of Appeals under CPLR 5601"]
        elif ruling_type == "affirmed":
            hooks = ["reargument under CPLR 2221(d)", "appeal to Court of Appeals under CPLR 5601"]
        else:
            hooks = ["reargument under CPLR 2221(d)"]

        # Extract citation from full text (e.g. "2026 NY Slip Op 01913")
        citation = ""
        if opinion_text:
            cite_match = re.search(r"\d{4}\s+NY\s+Slip\s+Op\s+\d+", opinion_text)
            if cite_match:
                citation = cite_match.group(0)

        leads.append({
            "source":          "courtlistener_ny",
            "case_name":       case_name,
            "caption":         case_name,
            "citation":        citation,
            "court":           r.get("court", "NY Appellate Division"),
            "court_id":        r.get("court_id", "nyappdiv"),
            "decision_date":   date_filed,
            "ruling_type":     ruling_type,
            "decision_type":   ruling_type,
            "score":           min(score, 95),
            "priority_score":  min(score, 95),
            "tier":            tier,
            "procedural_hooks": hooks,
            "timing_note": (
                "Under CPLR 2221(d), the reargument window runs from service of the order "
                "with notice of entry (typically 30 days). If notice of entry has not been "
                "served, the clock has not started."
            ),
            "snippet":         r.get("snippet", ""),
            "opinion_text":    opinion_text[:2000] if opinion_text else "",
            "opinion_html_url": html_url,
            "url":             url,
            "attorney_name":   "",
            "attorney_email":  "",
            "email":           "",
            "needs_enrichment": True,
        })

    leads.sort(key=lambda x: x["score"], reverse=True)
    return leads


def parse_slipop_listing(text):
    """Parse raw NY slip opinion listing text into structured case records.

    Accepts the concatenated text you get from the nycourts.gov slip opinion
    index pages (case names, index numbers, slip op numbers all run together).
    Returns a list of dicts ready for score_and_normalize or direct ingest.
    """
    # Split on slip op citations
    parts = re.split(r'(\d{4}\s+NY\s+Slip\s+Op\s+\d+)', text)

    cases = []
    for i in range(0, len(parts) - 1, 2):
        block = parts[i]
        citation = parts[i + 1] if i + 1 < len(parts) else ""

        # Extract case name
        name_match = re.match(r'^(.+?)(?:Index No\.|Docket No\.)', block)
        case_name = name_match.group(1).strip() if name_match else block.strip()
        case_name = case_name.replace("&amp;", "&")

        # Skip criminal cases
        if case_name.lower().startswith(("people v.", "people v ", "people ex rel.")):
            continue

        # Extract index/docket, appeal, case numbers
        idx_match = re.search(r'(?:Index|Docket) No\.\s*([^|]+)', block)
        app_match = re.search(r'Appeal No\.\s*([^|]+)', block)
        case_match = re.search(r'Case No\.\s*([^|]+?)$', block)

        slip_num = re.search(r'(\d+)$', citation).group(1) if citation else ""

        cases.append({
            "caseName":     case_name,
            "citation":     citation,
            "slip_op_num":  slip_num,
            "index_no":     (idx_match.group(1).strip() if idx_match else ""),
            "appeal_no":    (app_match.group(1).strip().replace("&amp;", "&") if app_match else ""),
            "court":        "Appellate Division of the Supreme Court of the State of New York",
            "court_id":     "nyappdiv",
            "dateFiled":    "",
            "absolute_url": "",
            "snippet":      "",
            "opinion_html_url": "",
            "nycourts_url": f"https://nycourts.gov/reporter/3dseries/2026/2026_{slip_num}.htm",
        })

    return cases


def ingest_slipops(cases, output_path=None):
    """Convert parsed slip op cases to scored leads and optionally merge."""
    leads = []
    for c in cases:
        name_lower = c["caseName"].lower()
        score = 60

        high_kw = ["owner", "realty", "llc", "corp", "inc", "contr", "fabricat",
                   "health", "hotel", "mgt", "auto", "insurance", "mortgage",
                   "construction", "labor"]
        for kw in high_kw:
            if kw in name_lower:
                score += 10
                break

        tier = "HIGH" if score >= 70 else "MEDIUM"

        leads.append({
            "source":           "nycourts_slipop",
            "case_name":        c["caseName"],
            "caption":          c["caseName"],
            "citation":         c.get("citation", ""),
            "slip_op_num":      c.get("slip_op_num", ""),
            "index_no":         c.get("index_no", ""),
            "appeal_no":        c.get("appeal_no", ""),
            "court":            c.get("court", "NY Appellate Division"),
            "court_id":         c.get("court_id", "nyappdiv"),
            "decision_date":    c.get("dateFiled", ""),
            "ruling_type":      "pending_enrichment",
            "decision_type":    "pending_enrichment",
            "score":            score,
            "priority_score":   score,
            "tier":             tier,
            "procedural_hooks": ["reargument under CPLR 2221(d)"],
            "timing_note":      "Fresh decision — not yet on CourtListener. Check nycourts.gov for full text.",
            "snippet":          "",
            "opinion_text":     "",
            "opinion_html_url": "",
            "url":              c.get("nycourts_url", ""),
            "attorney_name":    "",
            "attorney_email":   "",
            "email":            "",
            "needs_enrichment": True,
        })

    leads.sort(key=lambda x: x["score"], reverse=True)

    print(f"Parsed {len(leads)} civil cases from slip op listing:\n")
    for l in leads:
        tag = "HIGH" if l["tier"] == "HIGH" else "MED "
        print(f"  [{tag}] {l['citation']}  {l['case_name']}")

    if output_path:
        merge_into_queue(leads, output_path)
    else:
        out = PIPELINE / "ny_slipop_leads.json"
        with open(out, "w") as f:
            json.dump(leads, f, indent=2)
        print(f"\n✓ Wrote {len(leads)} leads → {out}")

    return leads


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

    print(f"✓ Added {len(new_leads)} new NY leads → {output_path} ({len(merged)} total)")


def list_alerts():
    """List existing CourtListener alerts."""
    cfg = load_config()
    headers = get_headers(cfg)
    
    try:
        resp = requests.get(
            "https://www.courtlistener.com/api/rest/v3/alerts/",
            headers=headers,
            timeout=10,
        )
        time.sleep(1)
        resp.raise_for_status()
        data = resp.json()
        
        alerts = data.get("results", [])
        print(f"=== ALERTS ({len(alerts)}) ===\n")
        for a in alerts:
            print(f"  Name: {a.get('name', 'Unnamed')}")
            print(f"  Query: {a.get('query', '')}")
            print(f"  Rate: {a.get('rate', '')}")
            print()
        
        if not alerts:
            print("  No alerts configured yet.")
        
    except requests.exceptions.RequestException as e:
        print(f"✗ API error: {e}")

def create_alert(query, name=None, rate="dly"):
    """Create a new CourtListener alert."""
    cfg = load_config()
    headers = get_headers(cfg)
    
    if not name:
        name = f"CourtReady — {query[:40]}"
    
    payload = {
        "name": name,
        "query": query,
        "rate": rate,  # dly = daily, wly = weekly, rt = real-time
    }
    
    try:
        resp = requests.post(
            "https://www.courtlistener.com/api/rest/v3/alerts/",
            headers=headers,
            json=payload,
            timeout=10,
        )
        time.sleep(1)
        
        if resp.status_code == 201:
            alert = resp.json()
            print(f"✓ Alert created: {alert.get('name', name)}")
            print(f"  Query: {query}")
            print(f"  Rate: {rate}")
            print(f"  ID: {alert.get('id', 'unknown')}")
        else:
            print(f"✗ Failed to create alert: {resp.status_code}")
            print(f"  {resp.text}")
        
    except requests.exceptions.RequestException as e:
        print(f"✗ API error: {e}")

def setup_default_alerts():
    """Set up standard CourtReady alerts for NY appellate signals."""
    # Note: alerts API v3 uses URL-param query format, not Lucene syntax
    # court IDs verified: nyappdiv, nyappterm, ny
    alerts_to_create = [
        {
            "name": "CourtReady — NY Summary Judgment",
            "query": 'q="summary judgment"&type=o&court=nyappdiv',
            "rate": "dly",
        },
        {
            "name": "CourtReady — NY Reversed/Modified",
            "query": 'q=(reversed OR modified)&type=o&court=nyappdiv',
            "rate": "dly",
        },
        {
            "name": "CourtReady — NY Motion to Dismiss",
            "query": 'q="motion to dismiss"&type=o&court=nyappdiv',
            "rate": "dly",
        },
        {
            "name": "CourtReady — NY CPLR 2221",
            "query": 'q="CPLR 2221"&type=o&court=nyappdiv',
            "rate": "wly",
        },
    ]
    
    print("=== SETTING UP DEFAULT ALERTS ===\n")
    for alert in alerts_to_create:
        create_alert(alert["query"], alert["name"], alert["rate"])
        print()
        time.sleep(2)  # Rate limiting

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    
    cmd = sys.argv[1]
    
    if cmd == "token" and len(sys.argv) >= 3:
        cfg = load_config()
        cfg["token"] = sys.argv[2]
        save_config(cfg)
        print(f"✓ API token saved.")
    
    elif cmd == "rss":
        days = None
        if "--days" in sys.argv:
            idx = sys.argv.index("--days")
            days = int(sys.argv[idx + 1]) if idx + 1 < len(sys.argv) else None
        append_path = None
        if "--append" in sys.argv:
            idx = sys.argv.index("--append")
            append_path = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else "analyzed_cases.json"
        full_text = "--full" in sys.argv
        results = pull_rss(days=days)
        if results:
            if full_text:
                print("Fetching full opinion text from storage.courtlistener.com...\n")
            leads = score_and_normalize(results, fetch_full_text=full_text)
            print(f"\nScored: {len(leads)} MEDIUM/HIGH leads from {len(results)} opinions")
            if append_path:
                merge_into_queue(leads, append_path)
            else:
                out = PIPELINE / "ny_leads.json"
                with open(out, "w") as f:
                    json.dump(leads, f, indent=2)
                print(f"✓ Wrote {len(leads)} scored leads → {out}")

    elif cmd == "ingest" and len(sys.argv) >= 3:
        input_file = sys.argv[2]
        append_path = None
        if "--append" in sys.argv:
            idx = sys.argv.index("--append")
            append_path = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else "analyzed_cases.json"
        with open(input_file) as f:
            raw_text = f.read()
        cases = parse_slipop_listing(raw_text)
        if cases:
            ingest_slipops(cases, output_path=append_path)
        else:
            print("No civil cases found in input.")

    elif cmd == "search":
        days = 14
        if "--days" in sys.argv:
            idx = sys.argv.index("--days")
            days = int(sys.argv[idx + 1]) if idx + 1 < len(sys.argv) else 14
        append_path = None
        if "--append" in sys.argv:
            idx = sys.argv.index("--append")
            append_path = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else "analyzed_cases.json"
        results = search_opinions(days=days)
        if results:
            leads = score_and_normalize(results)
            print(f"Scored: {len(leads)} MEDIUM/HIGH leads from {len(results)} opinions")
            if append_path:
                merge_into_queue(leads, append_path)
            else:
                out = PIPELINE / "ny_leads.json"
                with open(out, "w") as f:
                    json.dump(leads, f, indent=2)
                print(f"✓ Wrote {len(leads)} scored leads → {out}")
    
    elif cmd == "alerts":
        if len(sys.argv) >= 3 and sys.argv[2] == "list":
            list_alerts()
        elif len(sys.argv) >= 4 and sys.argv[2] == "create":
            create_alert(sys.argv[3])
        elif len(sys.argv) >= 3 and sys.argv[2] == "setup":
            setup_default_alerts()
        else:
            print("Usage: python3 courtlistener.py alerts [list|create|setup]")
    
    else:
        print(__doc__)
