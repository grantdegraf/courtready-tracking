import requests
import json
from html.parser import HTMLParser
from datetime import datetime

class CourtTableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cases = []
        self.in_table = False
        self.in_row = False
        self.in_cell = False
        self.cell_count = 0
        self.current_cells = []
        self.current_cell_text = ""
        self.current_url = ""
        
    def handle_starttag(self, tag, attrs):
        if tag == 'table':
            self.in_table = True
        elif tag == 'tr' and self.in_table:
            self.in_row = True
            self.cell_count = 0
            self.current_cells = []
        elif tag == 'td' and self.in_row:
            self.in_cell = True
            self.current_cell_text = ""
            self.current_url = ""
            # Check for links in cell
            for attr, value in attrs:
                if attr == 'href':
                    self.current_url = value
        elif tag == 'a' and self.in_cell:
            for attr, value in attrs:
                if attr == 'href':
                    self.current_url = value
    
    def handle_endtag(self, tag):
        if tag == 'table':
            self.in_table = False
        elif tag == 'tr' and self.in_row:
            if len(self.current_cells) >= 4:
                self.cases.append(self.current_cells)
            self.in_row = False
        elif tag == 'td' and self.in_cell:
            self.current_cells.append({
                'text': self.current_cell_text.strip(),
                'url': self.current_url
            })
            self.in_cell = False
            self.cell_count += 1
    
    def handle_data(self, data):
        if self.in_cell:
            self.current_cell_text += data

def extract_cases(url, court):
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        
        parser = CourtTableParser()
        parser.feed(response.text)
        
        cases = []
        for row in parser.cases:
            if len(row) >= 4:
                # Extract case name (column 0, prefer link if available)
                case_name = row[0]['text']
                case_url = row[0]['url'] if row[0]['url'] else ''
                
                # Docket number is column 2
                docket_num = row[2]['text']
                
                # Slip opinion is column 3
                slip_opinion = row[3]['text']
                
                if case_name and len(case_name) > 3:
                    cases.append({
                        'case_name': case_name,
                        'docket_number': docket_num,
                        'slip_opinion': slip_opinion,
                        'url': case_url if case_url else f"https://www.nycourts.gov/reporter/current/index/{court.lower()}.shtml",
                        'court': court
                    })
        
        return cases
    except Exception as e:
        print(f"Error extracting {court}: {e}")
        return []

# Extract AD2 and AD3
ad2_url = "https://www.nycourts.gov/reporter/current/index/aidxtable_2.shtml"
ad3_url = "https://www.nycourts.gov/reporter/current/index/aidxtable_3.shtml"

print("Extracting AD2 cases...")
ad2_cases = extract_cases(ad2_url, "AD2")
print(f"  Found {len(ad2_cases)} AD2 cases")

print("Extracting AD3 cases...")
ad3_cases = extract_cases(ad3_url, "AD3")
print(f"  Found {len(ad3_cases)} AD3 cases")

# Save combined data
output = {
    "extraction_date": datetime.now().strftime("%Y-%m-%d"),
    "ad2": {
        "total": len(ad2_cases),
        "cases": ad2_cases
    },
    "ad3": {
        "total": len(ad3_cases),
        "cases": ad3_cases
    }
}

with open('/sessions/youthful-vigilant-bardeen/mnt/pipeline/raw_nycourts_cases_20260417.json', 'w') as f:
    json.dump(output, f, indent=2)

print(f"\nTotal cases extracted: {len(ad2_cases) + len(ad3_cases)}")
print("Saved to raw_nycourts_cases_20260417.json")
