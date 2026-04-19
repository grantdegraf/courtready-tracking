import json
import re
import time
from datetime import datetime

# Sample extracted AD1 cases (from previous extraction)
ad1_cases = [
    {"case_name": "ABJ 105 LLC v Martinez", "href": "https://www.nycourts.gov/3dseries/2026_02051.pdf", "case_num": "2026_02051"},
    {"case_name": "Kaufman v Starbucks Corp.", "href": "https://www.nycourts.gov/3dseries/2026_02052.pdf", "case_num": "2026_02052"},
    {"case_name": "Deutsche Bank Natl. Trust Co. v Washington", "href": "https://www.nycourts.gov/3dseries/2026_02053.pdf", "case_num": "2026_02053"},
    {"case_name": "People v Medina", "href": "https://www.nycourts.gov/3dseries/2026_02054.pdf", "case_num": "2026_02054"},
    {"case_name": "Matter of M.K.A. (T.M.)", "href": "https://www.nycourts.gov/3dseries/2026_02055.pdf", "case_num": "2026_02055"},
]

def is_criminal_case(case_name):
    """Check if case is criminal (People v, People ex rel., etc.)"""
    criminal_patterns = [
        r"^People\s+v\.?\s+",
        r"^People\s+ex\s+rel\.?\s+",
    ]
    for pattern in criminal_patterns:
        if re.search(pattern, case_name.strip(), re.IGNORECASE):
            return True
    return False

def is_family_court_case(case_name):
    """Check if case is family court (Matter of X.Y. (A.B.) pattern with child initials)"""
    # Pattern: "Matter of [Name with initials/nickname] (Parent initials)"
    # Family court cases typically have child's name (often with initials) and parent initials in parens
    matter_pattern = r"^Matter\s+of\s+.*\([A-Z]\.[A-Z]\.\)$"
    if re.search(matter_pattern, case_name.strip()):
        return True
    return False

def filter_civil_cases(cases):
    """Filter out criminal and family court cases"""
    civil_cases = []
    filtered_out = {"criminal": [], "family_court": []}
    
    for case in cases:
        if is_criminal_case(case["case_name"]):
            filtered_out["criminal"].append(case["case_name"])
        elif is_family_court_case(case["case_name"]):
            filtered_out["family_court"].append(case["case_name"])
        else:
            civil_cases.append(case)
    
    return civil_cases, filtered_out

# Test filtering
civil_cases, filtered = filter_civil_cases(ad1_cases)

print(f"Total extracted cases: {len(ad1_cases)}")
print(f"\nFiltered results:")
print(f"  Civil cases remaining: {len(civil_cases)}")
print(f"  Criminal cases filtered: {len(filtered['criminal'])}")
print(f"  Family court cases filtered: {len(filtered['family_court'])}")

print(f"\nCriminal cases removed:")
for case in filtered["criminal"]:
    print(f"  - {case}")

print(f"\nFamily court cases removed:")
for case in filtered["family_court"]:
    print(f"  - {case}")

print(f"\nRemaining civil cases for fetching:")
for case in civil_cases:
    print(f"  - {case['case_name']} ({case['case_num']})")

# Save the civil cases for batch processing
with open("/sessions/youthful-vigilant-bardeen/mnt/pipeline/ad1_civil_cases.json", "w") as f:
    json.dump(civil_cases, f, indent=2)

print(f"\nSaved {len(civil_cases)} civil cases to ad1_civil_cases.json")
