#!/usr/bin/env python3
"""
CourtReady — Opt-Out / Blocklist System

Manages a permanent blocklist of firms/addresses that should never receive outreach.
Integrates with the pipeline: any send script checks this before dispatching.

Usage:
  python3 optout.py add <email> [--reason "reason"]
  python3 optout.py add-domain <domain> [--reason "reason"]
  python3 optout.py remove <email>
  python3 optout.py check <email>
  python3 optout.py list
  python3 optout.py import-killed   # imports killed leads from lead_tracker.json
"""

import json
import sys
import os
from datetime import datetime
from pathlib import Path

BLOCKLIST_PATH = Path(__file__).parent / "blocklist.json"

def load_blocklist():
    if BLOCKLIST_PATH.exists():
        with open(BLOCKLIST_PATH) as f:
            return json.load(f)
    return {"emails": {}, "domains": {}, "updated": None}

def save_blocklist(bl):
    bl["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(BLOCKLIST_PATH, "w") as f:
        json.dump(bl, f, indent=2)

def add_email(email, reason="manual opt-out"):
    bl = load_blocklist()
    email = email.lower().strip()
    bl["emails"][email] = {
        "reason": reason,
        "added": datetime.now().strftime("%Y-%m-%d"),
    }
    save_blocklist(bl)
    print(f"✓ Blocked: {email} ({reason})")

def add_domain(domain, reason="firm opt-out"):
    bl = load_blocklist()
    domain = domain.lower().strip()
    bl["domains"][domain] = {
        "reason": reason,
        "added": datetime.now().strftime("%Y-%m-%d"),
    }
    save_blocklist(bl)
    print(f"✓ Blocked domain: *@{domain} ({reason})")

def remove_email(email):
    bl = load_blocklist()
    email = email.lower().strip()
    if email in bl["emails"]:
        del bl["emails"][email]
        save_blocklist(bl)
        print(f"✓ Removed: {email}")
    else:
        print(f"✗ Not found: {email}")

def is_blocked(email):
    """Check if an email or its domain is blocked. Used by send scripts."""
    bl = load_blocklist()
    email = email.lower().strip()
    
    # Direct email match
    if email in bl["emails"]:
        return True, bl["emails"][email]["reason"]
    
    # Domain match
    domain = email.split("@")[-1] if "@" in email else ""
    if domain in bl["domains"]:
        return True, bl["domains"][domain]["reason"]
    
    return False, None

def check_email(email):
    blocked, reason = is_blocked(email)
    if blocked:
        print(f"✗ BLOCKED: {email} — {reason}")
    else:
        print(f"✓ CLEAR: {email}")
    return blocked

def list_all():
    bl = load_blocklist()
    print(f"=== BLOCKLIST (updated: {bl.get('updated', 'never')}) ===\n")
    print(f"Blocked emails ({len(bl['emails'])}):")
    for email, info in sorted(bl["emails"].items()):
        print(f"  ✗ {email:45s} — {info['reason']} (since {info['added']})")
    print(f"\nBlocked domains ({len(bl['domains'])}):")
    for domain, info in sorted(bl["domains"].items()):
        print(f"  ✗ *@{domain:42s} — {info['reason']} (since {info['added']})")

def import_killed():
    """Import killed leads from lead_tracker.json."""
    tracker_path = Path(__file__).parent / "lead_tracker.json"
    if not tracker_path.exists():
        print("✗ lead_tracker.json not found")
        return
    with open(tracker_path) as f:
        tracker = json.load(f)
    
    count = 0
    for lead in tracker.get("killed", []):
        email = lead["email"]
        reason = f"Duplicate sends: {lead['reason']} — {lead['case'][:40]}"
        add_email(email, reason)
        count += 1
    print(f"\nImported {count} killed leads to blocklist.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    
    cmd = sys.argv[1]
    
    if cmd == "add" and len(sys.argv) >= 3:
        reason = "manual opt-out"
        if "--reason" in sys.argv:
            idx = sys.argv.index("--reason")
            reason = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else reason
        add_email(sys.argv[2], reason)
    
    elif cmd == "add-domain" and len(sys.argv) >= 3:
        reason = "firm opt-out"
        if "--reason" in sys.argv:
            idx = sys.argv.index("--reason")
            reason = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else reason
        add_domain(sys.argv[2], reason)
    
    elif cmd == "remove" and len(sys.argv) >= 3:
        remove_email(sys.argv[2])
    
    elif cmd == "check" and len(sys.argv) >= 3:
        check_email(sys.argv[2])
    
    elif cmd == "list":
        list_all()
    
    elif cmd == "import-killed":
        import_killed()
    
    else:
        print(__doc__)
