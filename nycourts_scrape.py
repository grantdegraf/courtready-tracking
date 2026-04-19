#!/usr/bin/env python3
"""
NY Courts nycourts.gov browser scrape for AD1-AD4 civil cases.
Filters criminal/family cases, fetches decision pages, extracts ruling type & keywords, scores cases.
"""

import json
import re
import time
from datetime import datetime, timedelta
import requests
from urllib.parse import urljoin

BASE_URL = "https://www.nycourts.gov/reporter/current/index"
DEPARTMENTS = {
    "AD1": "aidxtable_1.shtml",
    "AD2": "aidxtable_2.shtml",
    "AD3": "aidxtable_3.shtml",
    "AD4": "aidxtable_4.shtml"
}

RULING_KEYWORDS = {
    "reversed": 15,
    "vacated": 15,
    "modified": 10,
    "remanded": 8,
    "denied": 5,
    "affirmed": 2,
    "dismissed": 5
}

CASE_KEYWORDS = {
    "labor law": 15,
    "construction": 15,
    "insurance": 12,
    "mortgage": 12,
    "foreclosure": 15,
    "employment": 12,
    "contract": 10,
    "breach": 10,
    "commercial": 10,
    "business": 8,
    "property": 8,
    "real estate": 8,
    "lease": 8,
    "tenant": 10,
    "landlord": 10,
    "medical malpractice": 15,
    "personal injury": 12,
    "negligence": 10,
    "liability": 8,
    "damages": 5,
    "securities": 12,
    "fraud": 12,
    "trademark": 10,
    "copyright": 10,
    "patent": 10
}

def extract_ruling_type(html):
    """Extract ruling type from decision page HTML."""
    for ruling in RULING_KEYWORDS.keys():
        if re.search(rf'\b{ruling}\b', html, re.IGNORECASE):
            return ruling
    return "affirmed"  # Default to affirmed if no ruling keyword found

def extract_keywords(html):
    """Extract relevant keywords from case decision."""
    found_keywords = []
    for keyword in CASE_KEYWORDS.keys():
        if re.search(rf'\b{keyword}\b', html, re.IGNORECASE):
            found_keywords.append(keyword)
    return found_keywords

def calculate_score(case_name, ruling_type, keywords):
    """Calculate case score."""
    score = 50  # Base score
    score += RULING_KEYWORDS.get(ruling_type, 0)
    for keyword in keywords:
        score += CASE_KEYWORDS.get(keyword, 0)
    return min(score, 100)  # Cap at 100

def extract_slip_opinion_number(url_text):
    """Extract slip opinion number from URL or text."""
    # Match pattern like "2026 NY Slip Op 02051"
    match = re.search(r'(\d{4})\s+NY\s+Slip\s+Op\s+(\d+)', url_text)
    if match:
        return f"{match.group(1)} NY Slip Op {match.group(2)}"
    return None

def fetch_case_page(case_url):
    """Fetch a case decision page and extract details."""
    try:
        resp = requests.get(case_url, timeout=10)
        resp.raise_for_status()
        return resp.text
    except Exception as e:
        print(f"Error fetching {case_url}: {e}")
        return None

def extract_ad1_cases():
    """Extract case links from AD1 index page."""
    print("Extracting AD1 cases...")
    url = f"{BASE_URL}/{DEPARTMENTS['AD1']}"
    
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        html = resp.text
        
        # Extract all case links matching /3dseries/ pattern
        case_links = re.findall(r'href="([^"]*3dseries[^"]*)"', html)
        full_urls = [urljoin(url, link) for link in case_links]
        
        print(f"Found {len(full_urls)} case links from AD1")
        return full_urls
    except Exception as e:
        print(f"Error extracting AD1: {e}")
        return []

def filter_civil_cases(case_urls):
    """Filter out criminal and family court cases."""
    civil_cases = []
    criminal_pattern = r'^People\s+(?:v\.|ex\s+rel\.)'
    family_pattern = r'^Matter\s+of\s+[A-Z]\.[A-Z]\.\s*\([A-Z]\.[A-Z]\)'
    
    for case_url in case_urls:
        case_name = case_url.split('/')[-1]
        if re.search(criminal_pattern, case_name, re.IGNORECASE):
            continue
        if re.search(family_pattern, case_name, re.IGNORECASE):
            continue
        civil_cases.append(case_url)
    
    return civil_cases

def process_cases(case_urls, department):
    """Fetch and process cases, extracting ruling type, keywords, and score."""
    processed = []
    
    for i, case_url in enumerate(case_urls):
        print(f"[{department}] Processing {i+1}/{len(case_urls)}...", end='\r')
        
        html = fetch_case_page(case_url)
        if not html:
            continue
        
        case_name = case_url.split('/')[-1]
        ruling_type = extract_ruling_type(html)
        keywords = extract_keywords(html)
        score = calculate_score(case_name, ruling_type, keywords)
        
        case_data = {
            "url": case_url,
            "case_name": case_name,
            "ruling_type": ruling_type,
            "keywords": keywords,
            "score": score,
            "department": department,
            "date_extracted": datetime.now().isoformat()
        }
        
        if score >= 50:  # Only keep MEDIUM and HIGH tier
            processed.append(case_data)
        
        # Rate limiting
        time.sleep(0.3)
    
    print(f"[{department}] Completed - {len(processed)} MEDIUM/HIGH tier cases")
    return processed

def load_analyzed_cases():
    """Load existing analyzed cases database."""
    try:
        with open('/sessions/youthful-vigilant-bardeen/mnt/pipeline/analyzed_cases.json', 'r') as f:
            return json.load(f)
    except:
        return []

def deduplicate(new_cases, existing_cases):
    """Deduplicate new cases against existing database."""
    existing_citations = set()
    existing_names = set()
    
    for case in existing_cases:
        if 'citation' in case:
            existing_citations.add(case['citation'])
        if 'case_name' in case:
            existing_names.add(case['case_name'])
    
    deduped = []
    for case in new_cases:
        citation = case.get('case_name', '')
        if citation not in existing_citations and citation not in existing_names:
            deduped.append(case)
    
    return deduped

def save_results(new_cases, existing_cases):
    """Append new cases to analyzed_cases.json and generate report."""
    combined = existing_cases + new_cases
    
    with open('/sessions/youthful-vigilant-bardeen/mnt/pipeline/analyzed_cases.json', 'w') as f:
        json.dump(combined, f, indent=2)
    
    # Generate report
    report = {
        "timestamp": datetime.now().isoformat(),
        "total_new_leads": len(new_cases),
        "total_cases_in_database": len(combined),
        "high_tier_count": len([c for c in new_cases if c.get('score', 0) >= 70]),
        "medium_tier_count": len([c for c in new_cases if 50 <= c.get('score', 0) < 70]),
        "new_cases": new_cases
    }
    
    with open('/sessions/youthful-vigilant-bardeen/mnt/pipeline/daily_pull_report_' + datetime.now().strftime('%Y%m%d') + '.json', 'w') as f:
        json.dump(report, f, indent=2)
    
    return report

def main():
    print("Starting nycourts.gov scrape for AD1-AD4...")
    
    # Load existing cases
    existing_cases = load_analyzed_cases()
    print(f"Loaded {len(existing_cases)} existing cases")
    
    all_new_cases = []
    
    # Process each department
    for dept, filename in list(DEPARTMENTS.items())[:1]:  # Start with AD1 only
        print(f"\n=== Processing {dept} ===")
        case_urls = extract_ad1_cases() if dept == "AD1" else []
        if not case_urls:
            print(f"No cases extracted from {dept}")
            continue
        
        civil_cases = filter_civil_cases(case_urls)
        print(f"Filtered to {len(civil_cases)} civil cases")
        
        processed_cases = process_cases(civil_cases, dept)
        deduped_cases = deduplicate(processed_cases, existing_cases)
        print(f"After dedup: {len(deduped_cases)} new cases")
        
        all_new_cases.extend(deduped_cases)
    
    # Save results
    report = save_results(all_new_cases, existing_cases)
    
    print(f"\n=== REPORT ===")
    print(f"Total new leads: {report['total_new_leads']}")
    print(f"HIGH tier: {report['high_tier_count']}")
    print(f"MEDIUM tier: {report['medium_tier_count']}")
    print(f"Database now contains: {report['total_cases_in_database']} total cases")

if __name__ == "__main__":
    main()
