#!/usr/bin/env python3
"""
Daily court decision pull and processing for CourtReady.
Extracts from nycourts.gov AD2 and AD3, filters to civil cases, scores, deduplicates, and prepares emails.
"""

import json
import re
import os
from datetime import datetime
from typing import List, Dict, Optional

# Load analyzed cases to avoid duplicates
ANALYZED_CASES_PATH = '/sessions/youthful-vigilant-bardeen/mnt/pipeline/analyzed_cases.json'

def load_analyzed_cases() -> Dict[str, set]:
    """Load existing analyzed cases for deduplication."""
    if os.path.exists(ANALYZED_CASES_PATH):
        with open(ANALYZED_CASES_PATH, 'r') as f:
            analyzed = json.load(f)
            citations = {case.get('citation') for case in analyzed}
            case_names = {case.get('case_name') for case in analyzed}
            return {'citations': citations, 'case_names': case_names}
    return {'citations': set(), 'case_names': set()}

def is_civil_case(case_name: str) -> bool:
    """Filter out criminal and family court cases."""
    # Criminal cases start with "People v"
    if re.match(r'^People\s+v\.?\s+', case_name):
        return False
    # Criminal cases with "ex rel"
    if re.match(r'^People\s+ex\s+rel\.?\s+', case_name):
        return False
    # Family court cases with "Matter of"
    if re.match(r'^Matter\s+of\s+.*\([A-Z]\.[A-Z]\.\)$', case_name):
        return False
    return True

def score_case(case_name: str, slip_opinion: str = '') -> int:
    """
    Score a case using the established algorithm.
    Base: 50 points
    Ruling bonuses: reversed/vacated +15, modified +10, remanded +8, denied/dismissed +5, affirmed +2
    Keyword bonuses: labor/construction/foreclosure +15, insurance/mortgage/employment +12, 
                     contract/personal injury +10, negligence/breach +8, appeal +3
    Cap: 100 points max
    """
    score = 50
    
    # Try to infer ruling from case name and slip opinion (would need full opinion text for accuracy)
    # For now, use keyword-based heuristics
    combined_text = (case_name + ' ' + slip_opinion).lower()
    
    # Ruling bonuses (heuristic - ideally from opinion text)
    if any(word in combined_text for word in ['reversed', 'vacated']):
        score += 15
    elif any(word in combined_text for word in ['modified']):
        score += 10
    elif any(word in combined_text for word in ['remanded']):
        score += 8
    elif any(word in combined_text for word in ['denied', 'dismissed']):
        score += 5
    elif any(word in combined_text for word in ['affirmed']):
        score += 2
    
    # Keyword bonuses
    if any(word in combined_text for word in ['labor', 'construction', 'foreclosure']):
        score += 15
    elif any(word in combined_text for word in ['insurance', 'mortgage', 'employment']):
        score += 12
    elif any(word in combined_text for word in ['contract', 'personal injury']):
        score += 10
    elif any(word in combined_text for word in ['negligence', 'breach']):
        score += 8
    
    if 'appeal' in combined_text:
        score += 3
    
    return min(score, 100)

def get_tier(score: int) -> str:
    """Assign tier based on score."""
    if score >= 70:
        return 'HIGH'
    elif score >= 50:
        return 'MEDIUM'
    else:
        return 'LOW'

def process_cases(ad2_cases: List[Dict], ad3_cases: List[Dict]) -> List[Dict]:
    """
    Process cases: filter, score, deduplicate.
    Returns list of new cases ready for outreach.
    """
    analyzed = load_analyzed_cases()
    new_cases = []
    
    all_cases = ad2_cases + ad3_cases
    
    for case in all_cases:
        # Filter to civil cases only
        if not is_civil_case(case['case_name']):
            continue
        
        # Skip if already analyzed
        if case['slip_opinion'] in analyzed['citations']:
            continue
        if case['case_name'] in analyzed['case_names']:
            continue
        
        # Score the case
        score = score_case(case['case_name'], case['slip_opinion'])
        tier = get_tier(score)
        
        # Only include HIGH and MEDIUM tier cases for outreach
        if score < 50:
            continue
        
        new_case = {
            'source': f'nycourts_{case["court"].lower()}',
            'case_name': case['case_name'],
            'citation': case['slip_opinion'],
            'court': f'Appellate Division, {case["court"]}',
            'ruling_type': 'unknown',  # Would need opinion parsing
            'score': score,
            'tier': tier,
            'keywords': [],
            'url': case['url'],
            'docket_number': case.get('docket_number', ''),
            'needs_enrichment': True,
            'extraction_date': datetime.now().isoformat()
        }
        
        new_cases.append(new_case)
    
    # Sort by score descending
    new_cases.sort(key=lambda x: x['score'], reverse=True)
    return new_cases

def main():
    # These would normally come from the Chrome extraction
    # For testing, we'll read from a fixture or use empty lists
    ad2_cases = []
    ad3_cases = []
    
    # Process
    new_cases = process_cases(ad2_cases, ad3_cases)
    
    # Output
    output = {
        'extraction_date': datetime.now().isoformat(),
        'total_new_cases': len(new_cases),
        'high_tier': len([c for c in new_cases if c['tier'] == 'HIGH']),
        'medium_tier': len([c for c in new_cases if c['tier'] == 'MEDIUM']),
        'cases': new_cases
    }
    
    # Save to file
    output_path = '/sessions/youthful-vigilant-bardeen/mnt/pipeline/new_cases_batch.json'
    with open(output_path, 'w') as f:
        json.dump(output, f, indent=2)
    
    print(json.dumps(output, indent=2))

if __name__ == '__main__':
    main()
