#!/usr/bin/env python3
"""
CourtReady — 2nd Circuit Federal Scraper
=========================================
Searches CourtListener for recent U.S. Court of Appeals, 2nd Circuit decisions
and identifies leads for federal post-judgment motion support.

Federal procedural hooks targeted:
  - Rule 59(e): Motion to alter/amend judgment (28 days from judgment)
  - Rule 60(b): Motion for relief from judgment (1 year / reasonable time)
  - Petition for panel rehearing / rehearing en banc (45 days in civil cases)
  - Certiorari to SCOTUS (90 days from final judgment)

Usage:
  python3 ca2_scraper.py                        # last 7 days
  python3 ca2_scraper.py --days 14              # last 14 days
  python3 ca2_scraper.py --days 7 --preview     # print scored leads
  python3 ca2_scraper.py --days 7 --output analyzed_cases_federal.json
  python3 ca2_scraper.py --days 7 --append analyzed_cases.json  # merge with NY queue
"""

import json
import sys
import time
import argparse
import requests
from pathlib import Path
from datetime import datetime, timedelta

PIPELINE = Path(__file__).parent
CONFIG_PATH = PIPELINE / "courtlistener_config.json"

# CourtListener court ID for 2nd Circuit
CA2_COURT = "ca2"

# Also include district courts in the 2nd Circuit footprint (SDNY, EDNY, NDNY, WDNY, D.Conn, D.Vt)
CA2_DISTRICT_COURTS = ["nysd", "nyed", "nynd", "nywd", "ctd", "vtd"]

# Keywords signaling a procedural opening after an adverse ruling
ADVERSE_SIGNALS = [
    '"summary judgment"',
    '"motion to dismiss"',
    '"Rule 59"',
    '"Rule 60"',
    '"rehearing"',
    '"reversed"',
    '"affirmed"',
    '"vacated"',
    '"remanded"',
    '"injunction denied"',
    '"preliminary injunction"',
]

# Keywords that elevate a case score
HIGH_VALUE_SIGNALS = [
    "reversed", "vacated", "remanded", "preliminary injunction",
    "class certification", "securities", "employment discrimination",
    "ERISA", "civil rights", "First Amendment", "Fourth Amendment",
]

MEDIUM_VALUE_SIGNALS = [
    "affirmed", "summary judgment", "motion to dismiss",
    "breach of contract", "fraud", "trademark", "patent",
    "arbitration", "Rule 12(b)(6)", "Rule 56",
]

# Federal procedural hooks by ruling type
FEDERAL_HOOKS = {
    "reversed": ["petition for panel rehearing under FRAP 35", "Rule 60(b) in district court"],
    "affirmed": ["petition for rehearing en banc under FRAP 35", "petition for certiorari (90-day window from judgment)"],
    "vacated": ["Rule 59(e) motion on remand", "Rule 60(b)(6) for extraordinary circumstances"],
    "remanded": ["Rule 59(e) motion to alter judgment on remand", "renewed summary judgment motion"],
    "default": ["Rule 59(e) motion to alter/amend judgment", "Rule 60(b) motion for relief"],
}

TIMING_BY_HOOK = {
    "Rule 59(e)": "28 days from entry of judgment — this window is jurisdictional and cannot be extended",
    "Rule 60(b)": "1 year for grounds (1)-(3); reasonable time for grounds (4)-(6)",
    "rehearing": "45 days from judgment in civil cases (FRAP 40); extensions require court order",
    "certiorari": "90 days from final judgment; extendable by application to Circuit Justice",
}


def load_config():
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            return json.load(f)
    return {"token": None}


def get_headers(cfg):
    if not cfg.get("token"):
        print("✗ No API token. Run: python3 courtlistener.py token <your-token>")
        sys.exit(1)
    return {"Authorization": f"Token {cfg['token']}"}


def score_case(result):
    """
    Score a 2nd Circuit decision for CourtReady outreach potential.

    CA2 scoring philosophy: CourtListener only indexes published (precedential)
    CA2 opinions. All civil published opinions are worth reaching out about —
    we floor civil cases at MEDIUM (50) and elevate based on subject matter and
    ruling type signals from snippet or case name.

    Returns (score: int, tier: str, ruling_type: str, hooks: list)
    """
    snippet = (result.get("snippet") or "").lower()
    case_name = (result.get("caseName") or "").lower()
    combined = snippet + " " + case_name

    score = 50  # floor: all civil CA2 published opinions start at MEDIUM

    # Determine ruling type from available text
    if "reversed" in combined:
        ruling_type = "reversed"
        score += 20
    elif "vacated" in combined:
        ruling_type = "vacated"
        score += 18
    elif "remanded" in combined:
        ruling_type = "remanded"
        score += 15
    elif "affirmed" in combined:
        ruling_type = "affirmed"
        score += 5
    elif "denied" in combined:
        ruling_type = "denied"
        score += 8
    else:
        ruling_type = "decided"
        score += 0

    # High-value subject matter
    high_kw = HIGH_VALUE_SIGNALS + [
        "capital", "financial", "bank", "mortgage", "hedge fund",
        "private equity", "investment", "arbitration", "real estate",
        "intellectual property", "patent", "trademark", "copyright",
    ]
    for kw in high_kw:
        if kw.lower() in combined:
            score += 12
            break

    # Medium-value signals
    for kw in MEDIUM_VALUE_SIGNALS + ["llc", "corp", "inc", "ltd", "lp", "llp"]:
        if kw.lower() in combined:
            score += 6
            break

    # Long case name often signals commercial complexity
    if " v. " in case_name and len(case_name) > 45:
        score += 4

    # Deprioritize pro se / prisoner cases
    pro_se_signals = ["pro se", "prisoner", "incarcerated", "parole", "probation",
                      "habeas", "§ 1983", "section 1983", "rikers"]
    for kw in pro_se_signals:
        if kw.lower() in combined:
            score -= 15
            break

    # Tier assignment
    if score >= 70:
        tier = "HIGH"
    elif score >= 50:
        tier = "MEDIUM"
    else:
        tier = "LOW"

    hooks = FEDERAL_HOOKS.get(ruling_type, FEDERAL_HOOKS["default"])

    return min(score, 95), tier, ruling_type, hooks


def build_timing_note(ruling_type, hooks):
    """Return the most urgent timing note for the lead's procedural path."""
    for hook_text in hooks:
        for key, note in TIMING_BY_HOOK.items():
            if key.lower() in hook_text.lower():
                return note
    return "Filing deadlines are running — prompt review is advisable."


def is_criminal_case(case_name):
    """Filter out federal criminal cases — not CourtReady's market."""
    name_lower = case_name.lower()
    criminal_prefixes = [
        "united states v.", "u.s. v.", "usa v.",
        "in re: kwok", "in re kwok",
    ]
    return any(name_lower.startswith(p) for p in criminal_prefixes)


def fetch_opinion_text(url, headers, max_chars=1500):
    """
    Optionally fetch the opinion page from CourtListener to extract ruling text.
    Returns plain-text snippet or empty string on failure.
    """
    try:
        resp = requests.get(url, headers=headers, timeout=12)
        time.sleep(1)
        if resp.status_code != 200:
            return ""
        # Look for opinion text between common markers
        text = resp.text
        # Strip HTML tags crudely
        import re as _re
        clean = _re.sub(r"<[^>]+>", " ", text)
        clean = _re.sub(r"\s+", " ", clean)
        # Find the ruling language section
        for marker in ["AFFIRMED", "REVERSED", "VACATED", "REMANDED", "DISMISSED"]:
            idx = clean.upper().find(marker)
            if idx != -1:
                return clean[max(0, idx-200):idx+500]
        return clean[:max_chars]
    except Exception:
        return ""


def search_ca2(days=7, max_results=20, include_districts=False, fetch_details=False):
    """
    Search CourtListener for recent 2nd Circuit civil decisions.
    Returns list of scored lead dicts.

    Note: CourtListener only indexes CA2 *published* opinions (~20-25/month).
    Summary orders (the majority of CA2 output) are not indexed. This is a
    CourtListener data limitation, not a scraper bug.
    """
    cfg = load_config()
    headers = get_headers(cfg)

    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

    courts = [CA2_COURT]
    if include_districts:
        courts.extend(CA2_DISTRICT_COURTS)

    # No keyword filter — CA2 snippets come back empty from CourtListener.
    # Fetch all opinions and filter/score from case name + optional detail fetch.
    params = {
        "type": "o",
        "filed_after": since,
        "court": ",".join(courts),
        "order_by": "dateFiled desc",
        "page_size": min(max_results, 20),
    }

    print(f"Searching CourtListener: 2nd Circuit published opinions since {since}")
    print(f"Courts: {', '.join(courts)}")
    print(f"Note: CL indexes ~20-25 CA2 published opinions/month (summary orders excluded)")
    print()

    try:
        resp = requests.get(
            "https://www.courtlistener.com/api/rest/v4/search/",
            headers=headers,
            params=params,
            timeout=15,
        )
        time.sleep(2)

        if resp.status_code == 401:
            print("✗ Authentication failed.")
            return []
        elif resp.status_code == 429:
            print("✗ Rate limited. Wait and retry.")
            return []

        resp.raise_for_status()
        data = resp.json()

        results = data.get("results", [])
        total = data.get("count", 0)
        print(f"Found {total} published opinions (showing {len(results)})")

        # Filter out criminal cases
        civil = [r for r in results if not is_criminal_case(r.get("caseName", ""))]
        print(f"Civil cases after criminal filter: {len(civil)}\n")

        leads = []
        for r in civil:
            # Optionally enrich with opinion text for better scoring
            if fetch_details and not r.get("snippet"):
                url = f"https://www.courtlistener.com{r.get('absolute_url', '')}"
                r["snippet"] = fetch_opinion_text(url, headers)

            score, tier, ruling_type, hooks = score_case(r)

            if tier == "LOW":
                continue

            case_name = r.get("caseName", "Unknown v. Unknown")
            date_filed = r.get("dateFiled", "")
            url = f"https://www.courtlistener.com{r.get('absolute_url', '')}"
            snippet = r.get("snippet", "")
            timing_note = build_timing_note(ruling_type, hooks)

            lead = {
                "source": "ca2_courtlistener",
                "case_name": case_name,
                "caption": case_name,
                "court": "U.S. Court of Appeals, 2nd Circuit",
                "court_id": CA2_COURT,
                "decision_date": date_filed,
                "ruling_type": ruling_type,
                "decision_type": ruling_type,
                "score": score,
                "priority_score": score,
                "tier": tier,
                "procedural_hooks": hooks,
                "timing_note": timing_note,
                "snippet": snippet,
                "url": url,
                "attorney_name": "",
                "attorney_email": "",
                "email": "",
                "needs_enrichment": True,
            }
            leads.append(lead)

        leads.sort(key=lambda x: x["score"], reverse=True)
        return leads

    except requests.exceptions.RequestException as e:
        print(f"✗ API error: {e}")
        return []


def print_leads(leads):
    """Pretty-print scored leads for review."""
    if not leads:
        print("No MEDIUM/HIGH leads found.")
        return

    print(f"{'='*70}")
    print(f"2nd Circuit Leads — {len(leads)} MEDIUM/HIGH tier")
    print(f"{'='*70}\n")

    for i, lead in enumerate(leads, 1):
        print(f"[{i:02d}] {lead['tier']:6s} | Score: {lead['score']:3d}")
        print(f"     Case:    {lead['case_name']}")
        print(f"     Ruling:  {lead['ruling_type'].upper()} | Date: {lead['decision_date']}")
        print(f"     Hook:    {lead['procedural_hooks'][0] if lead['procedural_hooks'] else 'n/a'}")
        print(f"     Timing:  {lead['timing_note'][:90]}...")
        print(f"     URL:     {lead['url']}")
        print()


def merge_into_queue(leads, output_path):
    """
    Append leads to an existing analyzed_cases.json, deduplicating by case_name.
    """
    existing = []
    path = Path(output_path)
    if path.exists():
        with open(path) as f:
            existing = json.load(f)
        existing_names = {c.get("case_name", c.get("caption", "")).lower() for c in existing}
    else:
        existing_names = set()

    new_leads = [l for l in leads if l["case_name"].lower() not in existing_names]
    merged = existing + new_leads
    merged.sort(key=lambda x: x.get("score", 0), reverse=True)

    with open(path, "w") as f:
        json.dump(merged, f, indent=2)

    print(f"✓ Added {len(new_leads)} new leads → {output_path}")
    print(f"  Total in queue: {len(merged)}")


def main():
    parser = argparse.ArgumentParser(description="CourtReady — 2nd Circuit lead scraper")
    parser.add_argument("--days", type=int, default=30,
                        help="Look back N days for decisions (default: 30 — CL CA2 volume is low)")
    parser.add_argument("--max", type=int, default=20,
                        help="Max results from CourtListener (default: 20)")
    parser.add_argument("--include-districts", action="store_true",
                        help="Also include SDNY/EDNY/NDNY/WDNY/D.Conn/D.Vt district decisions")
    parser.add_argument("--fetch-details", action="store_true",
                        help="Fetch opinion page for each case to extract ruling language (slower, better scoring)")
    parser.add_argument("--output",
                        help="Write scored leads to this JSON file (creates new)")
    parser.add_argument("--append",
                        help="Append new leads to existing analyzed_cases.json (deduplicates)")
    parser.add_argument("--preview", action="store_true",
                        help="Print leads to stdout, do not write file")
    args = parser.parse_args()

    leads = search_ca2(
        days=args.days,
        max_results=args.max,
        include_districts=args.include_districts,
        fetch_details=args.fetch_details,
    )

    if not leads:
        print("No leads to process.")
        return

    print_leads(leads)

    if args.append:
        merge_into_queue(leads, args.append)
    elif args.output:
        path = Path(args.output)
        with open(path, "w") as f:
            json.dump(leads, f, indent=2)
        print(f"✓ Wrote {len(leads)} leads → {path}")
    elif not args.preview:
        # Default: write to ca2_leads.json
        default_out = PIPELINE / "ca2_leads.json"
        with open(default_out, "w") as f:
            json.dump(leads, f, indent=2)
        print(f"✓ Wrote {len(leads)} leads → {default_out}")
        print(f"\nNext step:")
        print(f"  Enrich:    python3 find_email.py --input {default_out}")
        print(f"  Generate:  python3 outreach_generator.py --input {default_out} --output send_queue_federal.json")
        print(f"  Or merge:  python3 ca2_scraper.py --days 7 --append analyzed_cases.json")


if __name__ == "__main__":
    main()
