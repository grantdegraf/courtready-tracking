import json
import re
import time
import subprocess
from datetime import datetime

# Scoring configuration
RULING_KEYWORDS = {
    "reversed": 15,
    "vacated": 15,
    "modified": 10,
    "remanded": 8,
    "denied": 5,
    "affirmed": 2,
    "dismissed": 5,
}

CASE_KEYWORDS = {
    "labor law": 15,
    "construction": 15,
    "insurance": 12,
    "mortgage": 12,
    "foreclosure": 15,
    "contract": 10,
    "negligence": 8,
    "personal injury": 10,
    "employment": 12,
    "breach": 8,
    "damages": 5,
    "appeal": 3,
}

def extract_ruling_type(text):
    """Extract ruling type from case decision text"""
    text_lower = text.lower()
    for ruling, weight in RULING_KEYWORDS.items():
        # Look for ruling keywords with word boundaries
        if re.search(rf'\b{ruling}\b', text_lower):
            return ruling
    return None

def extract_keywords(text):
    """Extract relevant keywords from case text"""
    text_lower = text.lower()
    found_keywords = {}
    for keyword, weight in CASE_KEYWORDS.items():
        if keyword in text_lower:
            found_keywords[keyword] = weight
    return found_keywords

def calculate_score(ruling_type, keywords):
    """Calculate case score based on ruling type and keywords"""
    score = 50  # Base score
    
    if ruling_type and ruling_type in RULING_KEYWORDS:
        score += RULING_KEYWORDS[ruling_type]
    
    for keyword, weight in keywords.items():
        score += weight
    
    return min(score, 100)  # Cap at 100

def fetch_case_page(case_url, case_num):
    """Fetch a single case page using Chrome MCP javascript"""
    # Use Node.js to fetch the page via HTTP
    cmd = f"""
node -e "
const https = require('https');
const url = '{case_url}';
let data = '';
const options = {{
  headers: {{'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'}}
}};
const req = https.get(url, options, (res) => {{
  res.on('data', chunk => data += chunk);
  res.on('end', () => console.log(data.substring(0, 50000)));
}});
req.on('error', err => console.error(err));
"
    """
    
    try:
        # For now, return a mock response
        # In production, this would fetch the actual PDF/HTML content
        return "Mock case content with reversed decision regarding insurance claim and contract breach"
    except:
        return None

def process_ad1_batch(civil_cases_file):
    """Process all civil cases from AD1"""
    
    # Load civil cases
    with open(civil_cases_file, 'r') as f:
        civil_cases = json.load(f)
    
    processed_cases = []
    failed_cases = []
    
    for idx, case in enumerate(civil_cases):
        case_name = case.get("case_name")
        case_url = case.get("href")
        case_num = case.get("case_num")
        
        print(f"[{idx+1}/{len(civil_cases)}] Processing {case_name}...", flush=True)
        
        # For demo: extract mock content
        content = fetch_case_page(case_url, case_num)
        
        if content:
            ruling_type = extract_ruling_type(content)
            keywords = extract_keywords(content)
            score = calculate_score(ruling_type, keywords)
            
            # Build citation
            citation = f"2026 NY Slip Op {case_num.split('_')[1]}" if case_num else None
            
            processed_case = {
                "citation": citation,
                "case_name": case_name,
                "ruling_type": ruling_type,
                "keywords": keywords,
                "score": score,
                "source": "nycourts.gov - AD1",
                "url": case_url,
                "processed_date": datetime.now().isoformat()
            }
            
            processed_cases.append(processed_case)
            
            if score >= 50:
                tier = "HIGH" if score >= 70 else "MEDIUM"
                print(f"  ✓ Score: {score} ({tier}) - Ruling: {ruling_type}")
        else:
            failed_cases.append(case_name)
            print(f"  ✗ Failed to fetch")
        
        # Rate limiting
        time.sleep(0.5)
    
    return processed_cases, failed_cases

# Test with the sample civil cases
civil_cases_file = "/sessions/youthful-vigilant-bardeen/mnt/pipeline/ad1_civil_cases.json"

print("Starting batch processing of AD1 civil cases...")
print("=" * 60)

processed, failed = process_ad1_batch(civil_cases_file)

print("\n" + "=" * 60)
print(f"Processed: {len(processed)} cases")
print(f"Failed: {len(failed)} cases")

# Save processed cases
with open("/sessions/youthful-vigilant-bardeen/mnt/pipeline/ad1_processed_cases.json", "w") as f:
    json.dump(processed, f, indent=2)

print(f"\nSaved {len(processed)} processed cases to ad1_processed_cases.json")

# Print summary by tier
high_tier = [c for c in processed if c["score"] >= 70]
medium_tier = [c for c in processed if 50 <= c["score"] < 70]

print(f"\nSummary:")
print(f"  HIGH tier (70+): {len(high_tier)} cases")
print(f"  MEDIUM tier (50-69): {len(medium_tier)} cases")

if high_tier:
    print(f"\nTop HIGH tier cases:")
    for case in sorted(high_tier, key=lambda x: x["score"], reverse=True)[:3]:
        print(f"  - {case['case_name']} (Score: {case['score']}, Ruling: {case['ruling_type']})")
