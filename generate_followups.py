#!/usr/bin/env python3
"""
CourtReady — Generate follow-up emails for sent-once leads.
Short, deadline-focused, references the original outreach.
Also generates short first outreach for never-sent leads.
"""

import json
import imaplib
import email
from email.mime.text import MIMEText
from datetime import datetime, timedelta
import configparser
import time

PLAIN_SIGNATURE = """Happy to prepare a short procedural outline at no charge. Just let me know.

Regards,

Grant de Graf
Court Ready LLC
Tel: 212-444-1813
Website: courtready.net

Disclaimer:
Court Ready LLC provides litigation document preparation and research support. We are not a law firm and do not provide legal advice or legal representation. Use of our services does not create an attorney-client relationship. If this message reached you in error, please disregard.

To opt out of future emails, reply with "Unsubscribe" in the subject line."""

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

# ─── Case-specific follow-up data ──────────────────────────────────
# Each entry: concise 1-sentence case hook + deadline framing
FOLLOWUPS = [
    {
        "email": "pchatzinoff@dantziglaw.com",
        "case": "Breslin Brookhaven, LLC v Rose",
        "salutation": "Mr. Chatzinoff",
        "decision_date": "2026-03-25",
        "hook": "The Second Department reversed summary judgment and reinstated the complaint, finding the LLC operating agreement question unresolved.",
        "path": "reargument under CPLR 2221(d)",
    },
    {
        "email": "info@phillipslytle.com",
        "case": "Matter of AL Asphalt Corp. v Town of Hamburg",
        "salutation": "Counsel",
        "decision_date": "2026-03-20",
        "hook": "The Fourth Department modified the judgment, and the procedural posture leaves open questions on the contract interpretation issue.",
        "path": "reargument under CPLR 2221(d)",
    },
    {
        "email": "ljoseph@sjalegal.com",
        "case": "Capicotto v. Western N.Y. Med. Mgt., LLC",
        "salutation": "Ms. Joseph",
        "decision_date": "2026-03-20",
        "hook": "The Fourth Department affirmed the denial of leave to file a second amended complaint — the standard applied to the amendment may be worth a closer look.",
        "path": "reargument under CPLR 2221(d) on the leave-to-amend standard",
    },
    {
        "email": "hendricks@rupppfalzgraf.com",
        "case": "Big Moose Operations, LLC v. United Frontier Mut. Ins. Co.",
        "salutation": "Mr. Hendricks",
        "decision_date": "2026-03-20",
        "hook": "The Fourth Department modified the order on the Ordinance and Law coverage claim while leaving the pollution exclusion question open.",
        "path": "reargument or appeal on the coverage determination",
    },
    {
        "email": "lffesq@yahoo.com",
        "case": "Zormati v. Citibank, N.A.",
        "salutation": "Counsel",
        "decision_date": "2026-03-25",
        "hook": "The Second Department affirmed summary judgment dismissing the breach of contract claim — the court's treatment of the contractual notice provisions may warrant review.",
        "path": "reargument under CPLR 2221(d)",
    },
    {
        "email": "michael@michaelkennedykarlsonlaw.com",
        "case": "Branch Banking & Trust Co. v. Coote",
        "salutation": "Mr. Karlson",
        "decision_date": "2026-03-31",
        "hook": "The First Department affirmed the foreclosure judgment, relying on business records to establish RPAPL 1304 compliance — the evidentiary foundation may present a reviewable issue.",
        "path": "reargument under CPLR 2221(d) or appeal targeting the RPAPL 1304 notice proof",
    },
    {
        "email": "arychik@katzrychik.com",
        "case": "Daniello v. J.T. Magen & Co. Inc.",
        "salutation": "Mr. Rychik",
        "decision_date": "2026-03-31",
        "hook": "The First Department affirmed summary judgment on the indemnity claim against USIS — the scope of the contractual indemnification provision and the reargument procedural ruling may be challengeable.",
        "path": "appeal or motion for leave to appeal on the indemnity scope",
    },
    {
        "email": "intake@jtnylaw.com",
        "case": "American Tr. Ins. Co. v. Barakat PT PC",
        "salutation": "Mr. Kravchenko",
        "decision_date": "2026-03-25",
        "hook": "The Second Department reversed the renewed motion and reinstated the complaint strike under CPLR 3126(3) — a favorable ruling, but plaintiff may seek further review.",
        "path": "defensive preparation against any anticipated motion to restore the complaint",
    },
    {
        "email": "info@nelsonmaddenblack.com",
        "case": "Mendez v. Primitive Christian Church",
        "salutation": "Mr. Black",
        "decision_date": "2026-03-26",
        "hook": "The Appellate Division affirmed denial of the 3211(a)(1) and (a)(7) motions, finding the organizational documents insufficient to resolve the supervisory control question.",
        "path": "reargument under CPLR 2221(d) targeting the documentary evidence standard",
    },
    {
        "email": "dkleinmann@tarterkrinsky.com",
        "case": "Yong Hong Xie v. Lan Chen",
        "salutation": "Mr. Kleinmann",
        "decision_date": "2026-03-25",
        "hook": "The Second Department affirmed the denial of the protective order, holding the so-ordered stipulation is binding — there may be grounds to challenge scope relative to the claims.",
        "path": "reargument under CPLR 2221(d) or renewed application on scope",
    },
]

# Never-sent lead — short first outreach
FRESH_OUTREACH = [
    {
        "email": "troylaw@troypllc.com",
        "case": "Jin Gang Huang v. Long Hing Kitchen, Inc.",
        "salutation": "Counsel",
        "decision_date": "2026-03-25",
        "hook": "The Appellate Division reversed and reinstated the complaint against five individual defendants, and granted a default judgment of $21,259.19 in liquidated damages under the Wage Theft Prevention Act.",
        "path": "a motion to vacate under CPLR 5015(a) or reargument under CPLR 2221(d) regarding the individual liability findings",
    },
]


def days_until_deadline(decision_date_str, days=30):
    d = datetime.strptime(decision_date_str, "%Y-%m-%d")
    deadline = d + timedelta(days=days)
    remaining = (deadline - datetime.now()).days
    return remaining, deadline.strftime("%B %d, %Y")


def generate_followup(lead):
    """Generate short follow-up email for sent-once leads."""
    remaining, deadline_str = days_until_deadline(lead["decision_date"])

    if remaining <= 0:
        urgency = "the standard 30-day reargument window from the decision date may have already closed, but if the order has not yet been served with notice of entry, the clock has not started"
    elif remaining <= 5:
        urgency = f"if the order has been served with notice of entry near the decision date, the filing window could close as soon as {deadline_str}"
    else:
        urgency = f"depending on when the order was served with notice of entry, the filing window may close in the coming weeks"

    body = f"""{lead['salutation']},

Following up on my earlier message regarding {lead['case']}.

{lead['hook']}

The most direct path forward appears to be {lead['path']}. On timing: {urgency}.

Happy to prepare a short procedural outline at no charge. Just let me know.

{SIGNATURE}"""

    subject = f"Re: {lead['case']} — Timing Update"

    return {
        "to": lead["email"],
        "subject": subject,
        "body": body,
        "case": lead["case"],
        "type": "followup",
    }


def generate_first_outreach(lead):
    """Generate short first-touch email for never-sent leads."""
    remaining, deadline_str = days_until_deadline(lead["decision_date"])

    if remaining <= 5:
        timing = f"Depending on service of the order with notice of entry, the filing window may be tight."
    else:
        timing = f"The filing window turns on service of the order with notice of entry."

    body = f"""{lead['salutation']},

We reviewed the recent decision in {lead['case']}.

{lead['hook']}

There may be a basis for {lead['path']}. {timing}

We can prepare a short procedural outline at no charge if that would be useful.

{SIGNATURE}"""

    subject = f"{lead['case']} — Post-Decision Review"

    return {
        "to": lead["email"],
        "subject": subject,
        "body": body,
        "case": lead["case"],
        "type": "first_outreach",
    }


def save_draft_imap(msg_data, creds):
    """Save email as draft in Zoho via IMAP."""
    mime_msg = MIMEText(msg_data["body"], "plain")
    mime_msg["From"] = f"Grant de Graf <{creds['from_email']}>"
    mime_msg["To"] = msg_data["to"]
    mime_msg["Subject"] = msg_data["subject"]
    mime_msg["Reply-To"] = "grantdegraf@gmail.com"

    imap = imaplib.IMAP4_SSL("imap.zoho.com", 993)
    imap.login(creds["email"], creds["password"])
    imap.select("Drafts")
    result = imap.append(
        "Drafts", None, None, mime_msg.as_bytes()
    )
    imap.logout()
    return result[0] == "OK"


def load_creds():
    config = configparser.ConfigParser()
    config.read("/sessions/relaxed-epic-keller/mnt/ny-decisions/.zoho_creds")
    return {
        "email": config.get("zoho", "email"),
        "from_email": config.get("zoho", "from_email"),
        "password": config.get("zoho", "password"),
    }


if __name__ == "__main__":
    creds = load_creds()
    all_emails = []

    print("=== GENERATING FOLLOW-UPS (10 sent-once leads) ===\n")
    for lead in FOLLOWUPS:
        msg = generate_followup(lead)
        all_emails.append(msg)
        print(f"To: {msg['to']}")
        print(f"Subject: {msg['subject']}")
        print(f"Body length: {len(msg['body'])} chars")
        print(f"---")

    print(f"\n=== GENERATING FIRST OUTREACH (1 never-sent lead) ===\n")
    for lead in FRESH_OUTREACH:
        msg = generate_first_outreach(lead)
        all_emails.append(msg)
        print(f"To: {msg['to']}")
        print(f"Subject: {msg['subject']}")
        print(f"Body length: {len(msg['body'])} chars")
        print(f"---")

    # Save queue for review before pushing to Zoho
    with open("/sessions/relaxed-epic-keller/mnt/CourtReady/pipeline/followup_queue.json", "w") as f:
        json.dump(all_emails, f, indent=2)

    print(f"\n=== SAVING {len(all_emails)} DRAFTS TO ZOHO ===\n")
    success = 0
    for msg in all_emails:
        ok = save_draft_imap(msg, creds)
        status = "✓" if ok else "✗"
        print(f"  {status} {msg['to']:45s} — {msg['subject'][:60]}")
        if ok:
            success += 1
        time.sleep(1)

    print(f"\nDone: {success}/{len(all_emails)} drafts saved to Zoho.")
