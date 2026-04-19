#!/usr/bin/env python3
"""
CourtReady LitigationDesk — Email Send Engine
Sends outreach emails via Zoho SMTP from send_queue.json.

Usage:
  python3 send_engine.py --queue send_queue.json --preview     # dry run
  python3 send_engine.py --queue send_queue.json --send        # actually send
  python3 send_engine.py --queue send_queue.json --send --top 3  # send top 3 only
"""

import json
import sys
import smtplib
import ssl
import argparse
import configparser
import time
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path
from datetime import datetime


def load_creds(creds_path: str = None) -> dict:
    """Load Zoho SMTP credentials from .zoho_creds file."""
    paths_to_try = [
        creds_path,
        ".zoho_creds",
        str(Path.home() / "ny-decisions" / ".zoho_creds"),
        str(Path.home() / ".zoho_creds"),
    ]

    for p in paths_to_try:
        if p and Path(p).exists():
            cfg = configparser.ConfigParser()
            cfg.read(p)
            if 'zoho' in cfg:
                return {
                    "host": cfg['zoho'].get('host', 'smtp.zoho.com'),
                    "port": int(cfg['zoho'].get('port', '465')),
                    "email": cfg['zoho']['email'],
                    "password": cfg['zoho']['password'],
                    "from_email": cfg['zoho'].get('from_email', cfg['zoho']['email']),
                    "from_name": cfg['zoho'].get('from_name', 'LitigationDesk'),
                }

    print("Error: No .zoho_creds file found with [zoho] section")
    print("Expected format:")
    print("[zoho]")
    print("HOST=smtp.zoho.com")
    print("PORT=465")
    print("EMAIL=grant@degrafglobal.com")
    print("FROM_EMAIL=litigation@courtready.net")
    print("FROM_NAME=LitigationDesk")
    print("PASSWORD=your-16-char-app-password")
    sys.exit(1)


def send_email(creds: dict, to_email: str, to_name: str, subject: str, body: str) -> bool:
    """Send a single email via Zoho SMTP."""
    msg = MIMEMultipart("alternative")
    msg["From"] = f"{creds['from_name']} <{creds['from_email']}>"
    msg["To"] = f"{to_name} <{to_email}>" if to_name else to_email
    msg["Subject"] = subject
    msg["Reply-To"] = creds["from_email"]

    # Plain text version
    msg.attach(MIMEText(body, "plain"))

    try:
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(creds["host"], creds["port"], context=context) as server:
            server.login(creds["email"], creds["password"])
            server.send_message(msg)
        return True
    except smtplib.SMTPAuthenticationError as e:
        print(f"  AUTH ERROR: {e}")
        print("  Fix: Generate app password at accounts.zoho.com -> Security -> App Passwords")
        return False
    except Exception as e:
        print(f"  SEND ERROR: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Send outreach emails from queue")
    parser.add_argument("--queue", required=True, help="Path to send_queue.json")
    parser.add_argument("--creds", help="Path to .zoho_creds file")
    parser.add_argument("--send", action="store_true", help="Actually send (default: preview only)")
    parser.add_argument("--preview", action="store_true", help="Preview mode (default)")
    parser.add_argument("--top", type=int, default=0, help="Only process top N emails")
    parser.add_argument("--delay", type=int, default=5, help="Seconds between sends (default: 5)")
    args = parser.parse_args()

    queue_path = Path(args.queue)
    if not queue_path.exists():
        print(f"Error: {queue_path} not found")
        sys.exit(1)

    with open(queue_path) as f:
        queue = json.load(f)

    # Filter unsent only
    unsent = [e for e in queue if not e.get("sent", False)]

    if args.top > 0:
        unsent = unsent[:args.top]

    print(f"Queue: {len(queue)} total, {len(unsent)} to send")

    if not unsent:
        print("Nothing to send.")
        return

    if args.send:
        creds = load_creds(args.creds)
        print(f"Sending as: {creds['from_name']} <{creds['from_email']}>")
        print(f"Auth via: {creds['email']}")
        print(f"Delay: {args.delay}s between sends")
        print()

        sent_count = 0
        fail_count = 0

        for i, entry in enumerate(unsent, 1):
            print(f"[{i}/{len(unsent)}] {entry['to']} — {entry['subject'][:50]}...")

            ok = send_email(
                creds,
                entry["to"],
                entry.get("to_name", ""),
                entry["subject"],
                entry["body"]
            )

            if ok:
                entry["sent"] = True
                entry["sent_at"] = datetime.now().isoformat()
                sent_count += 1
                print(f"  SENT")
            else:
                fail_count += 1
                print(f"  FAILED")
                if fail_count >= 3:
                    print("Too many failures — stopping.")
                    break

            if i < len(unsent):
                time.sleep(args.delay)

        # Update queue file
        with open(queue_path, 'w') as f:
            json.dump(queue, f, indent=2)

        print(f"\nDone: {sent_count} sent, {fail_count} failed")

    else:
        # Preview mode
        for i, entry in enumerate(unsent, 1):
            print(f"\n{'='*60}")
            print(f"Email {i}/{len(unsent)} — {entry.get('tier', '?')} (score: {entry.get('score', '?')})")
            print(f"To: {entry.get('to_name', '')} <{entry['to']}>")
            print(f"From: {entry.get('from_name', 'LitigationDesk')} <{entry.get('from_email', '')}>")
            print(f"Subject: {entry['subject']}")
            print(f"{'='*60}")
            print(entry['body'][:500])
            if len(entry['body']) > 500:
                print(f"... ({len(entry['body'])} chars total)")


if __name__ == "__main__":
    main()
