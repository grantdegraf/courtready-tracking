#!/usr/bin/env python3
"""
CourtReady — Email Lookup CLI

Finds attorney email addresses using multiple strategies when addresses
bounce or aren't available. Designed to be run when an email bounces.

Strategies (in order):
1. Fix common typos in domain names
2. Search firm website patterns (info@, contact@, first.last@)
3. Verify email deliverability via SMTP VRFY / RCPT TO check
4. Search web for "[attorney name] [firm] email"

Usage:
  python3 find_email.py lookup "<attorney name>" "<firm name>"
  python3 find_email.py fix <bounced_email>
  python3 find_email.py verify <email>
  python3 find_email.py bounced               # process all bounced leads
"""

import sys
import re
import json
import smtplib
import socket
import dns.resolver
from pathlib import Path

PIPELINE = Path(__file__).parent

# Common domain typos and corrections
DOMAIN_FIXES = {
    "theconstrutionlaw.com": "theconstructionlaw.com",  # missing 'c'
    "rupppfalzgraf.com": "rupppfalzgraf.com",  # actually correct (triple p)
}

# Common firm email patterns
EMAIL_PATTERNS = [
    "{first}.{last}@{domain}",
    "{first}{last}@{domain}",
    "{first_initial}{last}@{domain}",
    "{first}@{domain}",
    "info@{domain}",
    "contact@{domain}",
]

def fix_domain(email):
    """Try to fix common domain typos."""
    if "@" not in email:
        return []
    
    local, domain = email.split("@", 1)
    fixes = []
    
    # Check known fixes
    if domain in DOMAIN_FIXES:
        fixes.append(f"{local}@{DOMAIN_FIXES[domain]}")
    
    # Try common typo patterns
    # Double letters that should be single
    for i in range(len(domain) - 1):
        if domain[i] == domain[i+1] and domain[i].isalpha():
            candidate = domain[:i] + domain[i+1:]
            fixes.append(f"{local}@{candidate}")
    
    # Missing letters (try inserting common letters at each position)
    for i in range(len(domain)):
        for c in 'aeioucnrstl':
            candidate = domain[:i] + c + domain[i:]
            fixes.append(f"{local}@{candidate}")
    
    # Filter to only domains that have valid MX records
    valid = []
    for fix in set(fixes):
        if fix != email:
            d = fix.split("@")[1]
            if check_mx(d):
                valid.append(fix)
    
    return valid

def check_mx(domain):
    """Check if domain has valid MX records."""
    try:
        answers = dns.resolver.resolve(domain, 'MX')
        return len(answers) > 0
    except:
        return False

def verify_email_smtp(email):
    """
    Attempt SMTP verification (RCPT TO check).
    Many servers reject this, so a failure doesn't mean invalid.
    """
    if "@" not in email:
        return False, "Invalid format"
    
    domain = email.split("@")[1]
    
    # Get MX record
    try:
        mx_records = dns.resolver.resolve(domain, 'MX')
        mx_host = str(sorted(mx_records, key=lambda r: r.preference)[0].exchange).rstrip('.')
    except:
        return False, f"No MX records for {domain}"
    
    # Try SMTP check
    try:
        smtp = smtplib.SMTP(timeout=10)
        smtp.connect(mx_host, 25)
        smtp.helo('courtready.net')
        smtp.mail('verify@courtready.net')
        code, msg = smtp.rcpt(email)
        smtp.quit()
        
        if code == 250:
            return True, "Accepted by mail server"
        elif code == 550:
            return False, "Rejected: mailbox does not exist"
        else:
            return None, f"Uncertain: code {code} — {msg.decode()}"
    except smtplib.SMTPServerDisconnected:
        return None, "Server disconnected (may block VRFY)"
    except socket.timeout:
        return None, "Connection timed out"
    except Exception as e:
        return None, f"Error: {str(e)}"

def generate_patterns(first_name, last_name, domain):
    """Generate candidate email addresses from name + domain."""
    candidates = []
    first = first_name.lower().strip()
    last = last_name.lower().strip()
    fi = first[0] if first else ""
    
    patterns = [
        f"{first}.{last}@{domain}",
        f"{first}{last}@{domain}",
        f"{fi}{last}@{domain}",
        f"{first}@{domain}",
        f"{last}@{domain}",
        f"{fi}.{last}@{domain}",
        f"info@{domain}",
        f"contact@{domain}",
    ]
    return list(dict.fromkeys(patterns))  # dedupe preserving order

def process_bounced():
    """Process all bounced leads from lead_tracker.json."""
    tracker_path = PIPELINE / "lead_tracker.json"
    if not tracker_path.exists():
        print("✗ lead_tracker.json not found")
        return
    
    with open(tracker_path) as f:
        tracker = json.load(f)
    
    bounced = tracker.get("bounced", [])
    if not bounced:
        print("No bounced leads found.")
        return
    
    print(f"=== PROCESSING {len(bounced)} BOUNCED LEADS ===\n")
    
    for lead in bounced:
        email = lead["email"]
        case = lead["case"]
        error = lead["error"]
        
        print(f"--- {case} ---")
        print(f"  Bounced: {email}")
        print(f"  Error: {error}")
        
        # Try domain fix
        fixes = fix_domain(email)
        if fixes:
            print(f"  Suggested fixes:")
            for fix in fixes[:5]:
                print(f"    → {fix}")
        
        # Check if domain has MX
        domain = email.split("@")[1]
        has_mx = check_mx(domain)
        print(f"  Domain MX ({domain}): {'✓ valid' if has_mx else '✗ no MX records'}")
        
        print()

def lookup(attorney_name, firm_name):
    """Look up email for an attorney at a firm."""
    print(f"Looking up: {attorney_name} at {firm_name}")
    
    # Extract domain from firm name (rough heuristic)
    firm_clean = re.sub(r'[,&.]', '', firm_name.lower())
    firm_words = firm_clean.split()
    
    # Try common domain patterns
    possible_domains = []
    if len(firm_words) >= 2:
        possible_domains.append(f"{''.join(firm_words[:2])}.com")
        possible_domains.append(f"{firm_words[0]}{firm_words[1]}.com")
    if len(firm_words) >= 1:
        possible_domains.append(f"{firm_words[0]}.com")
        possible_domains.append(f"{firm_words[0]}law.com")
        possible_domains.append(f"{firm_words[0]}legal.com")
    
    # Filter to domains with MX records
    valid_domains = [d for d in possible_domains if check_mx(d)]
    
    if not valid_domains:
        print(f"  No valid domains found from firm name patterns.")
        print(f"  Tried: {', '.join(possible_domains)}")
        print(f"  → Recommend manual web search for firm website")
        return
    
    # Parse attorney name
    parts = attorney_name.strip().split()
    first = parts[0] if parts else ""
    last = parts[-1] if len(parts) > 1 else parts[0]
    
    print(f"  Valid domains: {', '.join(valid_domains)}")
    
    for domain in valid_domains:
        candidates = generate_patterns(first, last, domain)
        print(f"\n  Candidates for {domain}:")
        for c in candidates:
            print(f"    {c}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    
    cmd = sys.argv[1]
    
    if cmd == "fix" and len(sys.argv) >= 3:
        email = sys.argv[2]
        print(f"Attempting to fix: {email}")
        domain = email.split("@")[1]
        has_mx = check_mx(domain)
        print(f"  Domain MX ({domain}): {'✓ valid' if has_mx else '✗ no MX records'}")
        fixes = fix_domain(email)
        if fixes:
            print(f"  Suggested alternatives:")
            for fix in fixes[:10]:
                print(f"    → {fix}")
        else:
            print(f"  No automatic fixes found")
    
    elif cmd == "verify" and len(sys.argv) >= 3:
        email = sys.argv[2]
        ok, msg = verify_email_smtp(email)
        status = "✓" if ok else ("?" if ok is None else "✗")
        print(f"  {status} {email}: {msg}")
    
    elif cmd == "lookup" and len(sys.argv) >= 4:
        lookup(sys.argv[2], sys.argv[3])
    
    elif cmd == "bounced":
        process_bounced()
    
    else:
        print(__doc__)
