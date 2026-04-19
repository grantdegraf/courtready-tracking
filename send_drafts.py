#!/usr/bin/env python3
"""
CourtReady LitigationDesk — Send Drafts
========================================
Sends outreach emails from Zoho Drafts via SMTP (HTML format), logs each
send to send_log.json, deletes the draft automatically, and updates
lead_tracker.json.

Usage:
  python3 send_drafts.py            # interactive: review all, confirm before sending
  python3 send_drafts.py --dry-run  # list drafts only, send nothing
  python3 send_drafts.py --batch F2  # send only [F2] follow-ups
  python3 send_drafts.py --batch new # send only new first-outreach drafts

The script will NEVER send to blocklisted addresses (opt-outs / killed leads).
"""

import imaplib
import smtplib
import email
import json
import argparse
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import decode_header
from datetime import datetime
from pathlib import Path
import time

# ─── Config ───────────────────────────────────────────────────────────────────
IMAP_HOST  = "imap.zoho.com"
IMAP_PORT  = 993
SMTP_HOST  = "smtp.zoho.com"
SMTP_PORT  = 587
EMAIL_ADDR = "info@courtready.net"
PASSWORD   = "NXpcs9Nqxnx3"

PIPELINE_DIR   = Path(__file__).parent
TRACKER_PATH   = PIPELINE_DIR / "lead_tracker.json"
BLOCKLIST_PATH = PIPELINE_DIR / "blocklist.json"
LOG_PATH       = PIPELINE_DIR / "send_log.json"

NON_OUTREACH_SUBJECTS = ["Test", "Re:You've", "API use milestone"]

# ─── HTML Templates ───────────────────────────────────────────────────────────
HTML_SIGNATURE = """\
<br>
<p style="margin:0 0 14px 0;">Happy to prepare a short procedural outline at no charge. Just let me know.</p>
<p style="margin:0 0 14px 0;">Regards,</p>
<p style="margin:0 0 14px 0; line-height:1.6;">
  <strong>Grant de Graf</strong><br>
  Court Ready LLC<br>
  Tel: 212-444-1813<br>
  Website: <a href="https://courtready.net" style="color:#1a1a1a;">courtready.net</a>
</p>
<hr style="border:none; border-top:1px solid #cccccc; margin:18px 0;">
<p style="font-size:11px; color:#888888; margin:0 0 6px 0; line-height:1.5;">
  <strong>Disclaimer:</strong><br>
  Court Ready LLC provides litigation document preparation and research support.
  We are not a law firm and do not provide legal advice or legal representation.
  Use of our services does not create an attorney-client relationship.
  If this message reached you in error, please disregard.
</p>
<p style="font-size:11px; color:#888888; margin:0; line-height:1.5;">
  To opt out of future emails, reply with &ldquo;Unsubscribe&rdquo; in the subject line.
</p>"""

PLAIN_SIGNATURE = """Happy to prepare a short procedural outline at no charge. Just let me know.

Regards,

Grant de Graf
Court Ready LLC
Tel: 212-444-1813
Website: courtready.net

Disclaimer:
Court Ready LLC provides litigation document preparation and research support. We are not a law firm and do not provide legal advice or legal representation. Use of our services does not create an attorney-client relationship. If this message reached you in error, please disregard.

To opt out of future emails, reply with "Unsubscribe" in the subject line."""


def plain_to_html(text):
    """Convert plain-text email body to HTML paragraphs."""
    # Split on blank lines → paragraphs
    paragraphs = [p.strip() for p in text.strip().split("\n\n") if p.strip()]
    html_paras = []
    for p in paragraphs:
        # Within a paragraph, convert single newlines to <br>
        inner = p.replace("\n", "<br>")
        html_paras.append(f'<p style="margin:0 0 14px 0;">{inner}</p>')
    return "\n".join(html_paras)


def build_html_email(plain_body):
    """Wrap body + signature in a full HTML email."""
    body_html = plain_to_html(plain_body)
    return f"""\
<!DOCTYPE html>
<html>
<head><meta charset="UTF-8"></head>
<body style="font-family:Arial,sans-serif; font-size:14px; color:#1a1a1a; line-height:1.6; max-width:600px; margin:0; padding:0;">
{body_html}
{HTML_SIGNATURE}
</body>
</html>"""


def build_mime_message(subject, to_addr, plain_body):
    """Build a multipart/alternative MIME message (plain + HTML)."""
    msg = MIMEMultipart("alternative")
    msg["From"]    = EMAIL_ADDR
    msg["To"]      = to_addr
    msg["Subject"] = subject

    plain_full = plain_body.rstrip() + PLAIN_SIGNATURE
    html_full  = build_html_email(plain_body.rstrip())

    msg.attach(MIMEText(plain_full, "plain", "utf-8"))
    msg.attach(MIMEText(html_full,  "html",  "utf-8"))
    return msg


# ─── IMAP / SMTP helpers ──────────────────────────────────────────────────────
def decode_str(s):
    if s is None:
        return ""
    parts = decode_header(s)
    result = []
    for part, enc in parts:
        if isinstance(part, bytes):
            result.append(part.decode(enc or "utf-8", errors="replace"))
        else:
            result.append(str(part))
    return " ".join(result)

def load_blocklist():
    if not BLOCKLIST_PATH.exists():
        return set()
    data = json.loads(BLOCKLIST_PATH.read_text())
    return {e.lower() for e in data.get("emails", {}).keys()}

def load_tracker():
    if not TRACKER_PATH.exists():
        return {}
    return json.loads(TRACKER_PATH.read_text())

def log_send(entry):
    log = json.loads(LOG_PATH.read_text()) if LOG_PATH.exists() else []
    log.append(entry)
    LOG_PATH.write_text(json.dumps(log, indent=2))

def update_tracker(to_addr, subject):
    tracker = load_tracker()
    for lead in tracker.get("new_batch_draft_ready", []):
        if lead.get("email", "").lower() == to_addr.lower():
            lead["status"]       = "SENT_ONCE"
            lead["sent_date"]    = datetime.now().strftime("%Y-%m-%d")
            lead["sent_subject"] = subject
    TRACKER_PATH.write_text(json.dumps(tracker, indent=2))

def fetch_drafts(imap, batch_filter=None):
    imap.select("Drafts")
    _, data = imap.search(None, "ALL")
    ids = data[0].split()

    drafts = []
    for uid in ids:
        _, msg_data = imap.fetch(uid, "(RFC822)")
        raw = msg_data[0][1]
        msg = email.message_from_bytes(raw)
        subj = decode_str(msg["Subject"])
        to   = decode_str(msg["To"])

        if any(s in subj for s in NON_OUTREACH_SUBJECTS):
            continue
        if batch_filter == "F2"  and "[F2]" not in subj:
            continue
        if batch_filter == "new" and "[F2]" in subj:
            continue

        # Extract plain text body (strip existing signature — we'll rebuild as HTML)
        plain_body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    plain_body = part.get_payload(decode=True).decode("utf-8", errors="replace")
                    break
        else:
            payload = msg.get_payload(decode=True)
            plain_body = payload.decode("utf-8", errors="replace") if payload else ""

        # Strip old signature — keep only the case-specific body
        for marker in [
            "\nHappy to prepare",
            "\nWe can prepare a short procedural outline",
            "\nRegards,",
            "\nGrant de Graf",
        ]:
            idx = plain_body.find(marker)
            if idx != -1:
                plain_body = plain_body[:idx]
                break
        plain_body = plain_body.strip()

        # Normalise To
        clean_to = to.strip().strip('"')
        if "<" in clean_to:
            clean_to = clean_to.split("<")[1].rstrip(">").strip()

        drafts.append({
            "uid":        uid,
            "to":         clean_to,
            "subject":    subj,
            "plain_body": plain_body,
        })

    return drafts

def send_email(subject, to_addr, plain_body):
    msg = build_mime_message(subject, to_addr, plain_body)
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.login(EMAIL_ADDR, PASSWORD)
        smtp.sendmail(EMAIL_ADDR, [to_addr], msg.as_string())

def delete_draft(imap, uid):
    imap.select("Drafts")
    imap.store(uid, "+FLAGS", "\\Deleted")
    imap.expunge()


# ─── Main ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="CourtReady — Send Drafts")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--batch",   type=str, default=None,
                        help="'F2' for follow-ups, 'new' for first-outreach")
    parser.add_argument("--yes", "-y", action="store_true",
                        help="Skip confirmation prompt (for automated/scheduled runs)")
    args = parser.parse_args()

    blocked = load_blocklist()

    print("Connecting to Zoho...", end=" ", flush=True)
    imap = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
    imap.login(EMAIL_ADDR, PASSWORD)
    print("OK\n")

    drafts = fetch_drafts(imap, batch_filter=args.batch)
    if not drafts:
        print("No matching drafts found.")
        imap.logout()
        return

    label = f"[{args.batch.upper()}] " if args.batch else ""
    print(f"{'DRY RUN — ' if args.dry_run else ''}Found {len(drafts)} {label}draft(s):\n")

    for i, d in enumerate(drafts, 1):
        is_blocked = d["to"].lower() in blocked
        tag  = "  [BLOCKED]" if is_blocked else f"  [{i:02d}]      "
        kind = "follow-up  " if "[F2]" in d["subject"] else "new        "
        print(f"{tag} {kind} | {d['to'][:40]:40s} | {d['subject'][:50]}")

    if args.dry_run:
        print("\nDry run complete. Nothing sent.")
        imap.logout()
        return

    sendable      = [d for d in drafts if d["to"].lower() not in blocked]
    blocked_count = len(drafts) - len(sendable)
    print(f"\n{len(sendable)} sendable | {blocked_count} blocked")

    if args.yes:
        confirm = "yes"
    else:
        confirm = input(f"\nSend all {len(sendable)} emails now? [yes/no]: ").strip().lower()
    if confirm not in ("yes", "y"):
        print("Aborted.")
        imap.logout()
        return

    print()
    sent = failed = 0
    for d in sendable:
        try:
            send_email(d["subject"], d["to"], d["plain_body"])
            delete_draft(imap, d["uid"])
            log_send({
                "timestamp": datetime.now().isoformat(),
                "to":        d["to"],
                "subject":   d["subject"],
                "status":    "sent",
                "format":    "html",
                "batch":     args.batch or "all",
            })
            update_tracker(d["to"], d["subject"])
            print(f"  ✓  {d['to'][:40]:40s} | {d['subject'][:48]}")
            sent += 1
            time.sleep(0.8)
        except Exception as e:
            log_send({
                "timestamp": datetime.now().isoformat(),
                "to":        d["to"],
                "subject":   d["subject"],
                "status":    f"failed: {e}",
                "batch":     args.batch or "all",
            })
            print(f"  ✗  FAILED {d['to']}: {e}")
            failed += 1

    imap.logout()
    print(f"\n── Receipt {'─'*35}")
    print(f"   Sent:    {sent}")
    print(f"   Failed:  {failed}")
    print(f"   Blocked: {blocked_count}")
    print(f"   Log:     {LOG_PATH}")
    print(f"{'─'*46}")

if __name__ == "__main__":
    main()
