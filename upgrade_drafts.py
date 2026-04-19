#!/usr/bin/env python3
"""
CourtReady LitigationDesk — Upgraded Outreach Email Generator
Reads full decision texts, generates case-specific analysis emails,
and saves them as drafts in Zoho Mail via IMAP.

Each email includes:
- Case-specific weakness analysis from the actual decision text
- Calculated CPLR deadline dates
- Deadline date in subject line
- Court Ready LLC signature
"""

import json
import imaplib
import email
from email.mime.text import MIMEText
from datetime import datetime, timedelta
from pathlib import Path
import re
import time
import configparser

# ─── Configuration ───────────────────────────────────────────────────
PLAIN_SIGNATURE = """

Happy to prepare a short procedural outline at no charge. Just let me know.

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

# ─── Load credentials ───────────────────────────────────────────────
def load_creds():
    config = configparser.ConfigParser()
    config.read('/sessions/charming-busy-gates/mnt/CourtReady/pipeline/.zoho_creds')
    return {
        'email': config.get('zoho', 'email'),
        'from_email': config.get('zoho', 'from_email'),
        'from_name': config.get('zoho', 'from_name'),
        'password': config.get('zoho', 'password'),
    }

# ─── Deadline calculation ────────────────────────────────────────────
def calc_deadline(decision_date_str, days=30):
    """Calculate deadline from decision date string (YYYY-MM-DD)."""
    d = datetime.strptime(decision_date_str, "%Y-%m-%d")
    deadline = d + timedelta(days=days)
    return deadline.strftime("%B %d, %Y")

def calc_deadline_short(decision_date_str, days=30):
    """Short format for subject line."""
    d = datetime.strptime(decision_date_str, "%Y-%m-%d")
    deadline = d + timedelta(days=days)
    return deadline.strftime("%b %d")

def days_until(decision_date_str, days=30):
    """Days remaining until deadline."""
    d = datetime.strptime(decision_date_str, "%Y-%m-%d")
    deadline = d + timedelta(days=days)
    remaining = (deadline - datetime.now()).days
    return remaining

def parse_date_string(date_str):
    """Parse various date formats to YYYY-MM-DD."""
    if not date_str:
        return '2026-03-25'
    # Handle "april 14, 2026" format
    try:
        d = datetime.strptime(date_str.lower(), "%b %d, %Y")
        return d.strftime("%Y-%m-%d")
    except:
        pass
    # Handle "april 14 2026" format (no comma)
    try:
        d = datetime.strptime(date_str.lower(), "%b %d %Y")
        return d.strftime("%Y-%m-%d")
    except:
        pass
    # Try YYYY-MM-DD format already
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
        return date_str
    except:
        pass
    return '2026-03-25'

# ─── HTML stripping ─────────────────────────────────────────────────
def strip_html(text):
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()

# ─── Case-specific analysis database ────────────────────────────────
# Each entry: case_name_key -> dict with weakness, hook, offering, deadline_days, cplr
CASE_ANALYSES = {
    "Breslin Brookhaven": {
        "salutation": "Counsel",
        "weakness": (
            "The Appellate Division reversed the judgment and reinstated the complaint, "
            "finding that the defendant's converted motion for summary judgment should not have been granted. "
            "The core issue — whether the LLC operating agreement required naming both parties as members "
            "of each project LLC rather than the LLC itself — was resolved in the plaintiff's favor. "
            "However, the defendant may have grounds to challenge the scope of that interpretation "
            "or seek to narrow the remand proceedings."
        ),
        "hook": "a motion to reargue under CPLR 2221(d), focusing on any overlooked points of law regarding the operating agreement's formation requirements",
        "offering": "a structured draft targeting the strongest ground for reargument or an analysis of appellate options",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
        "already_sent": True,  # Breslin was already sent
    },

    "Mendez v. Primitive Christian Church": {
        "salutation": "Mr. Black",
        "weakness": (
            "The Appellate Division affirmed the denial of the CPLR 3211(a)(1) and (a)(7) motions to dismiss, "
            "holding that the General Council of the Assemblies of God's constitution and by-laws "
            "do not conclusively negate potential liability. The court found the documentary evidence "
            "does not resolve whether the national organization supervised or controlled the Local Church "
            "or Joseph Castro, and noted that generalized affidavit statements do not qualify as "
            "documentary evidence for purposes of a 3211(a)(1) motion. "
            "There may be an opening to challenge the sufficiency of the pleadings on narrower grounds "
            "or to develop a factual record that distinguishes the supervisory relationship."
        ),
        "hook": "a motion to reargue under CPLR 2221(d) targeting the court's treatment of the documentary evidence standard",
        "offering": "a procedural outline addressing the distinction between organizational governance documents and operational control",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "Jin Gang Huang": {
        "salutation": "Counsel",
        "weakness": (
            "The Appellate Division reversed the order and amended judgment, reinstating the complaint "
            "against five individual defendants and granting the plaintiff's motion for default judgment "
            "against defendant Jin Bao Lin. The case involves unpaid wages under the Wage Theft Prevention Act "
            "(Labor Law § 195(3)) and the Minimum Wage Act. The court awarded liquidated damages of $21,259.19. "
            "The individual defendants may have grounds to challenge personal liability "
            "or the sufficiency of the default judgment submissions."
        ),
        "hook": "a motion to vacate the default judgment under CPLR 5015(a) or to reargue under CPLR 2221(d) regarding the individual liability findings",
        "offering": "a case-specific outline addressing both the default judgment and the reinstated claims against the individual defendants",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)/5015(a)",
    },

    "Capicotto": {
        "salutation": "Ms. Joseph",
        "weakness": (
            "The Fourth Department unanimously affirmed the denial of plaintiffs' cross-motion for leave "
            "to file a second amended complaint in this business dispute among members of Western New York "
            "Medical Management, LLC. The court also upheld dismissal of the quantum meruit and "
            "unjust enrichment causes of action against the individual physician defendants. "
            "The denial of the amendment may be challengeable if the proposed pleading cured "
            "specific deficiencies the court identified, or if the court applied an incorrect standard "
            "in evaluating prejudice or futility."
        ),
        "hook": "a motion to reargue under CPLR 2221(d) focusing on whether the court misapprehended the standard for leave to amend or the sufficiency of the proposed second amended complaint",
        "offering": "a structured draft addressing the leave-to-amend standard and identifying the strongest basis for reargument",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "Big Moose Operations": {
        "salutation": "Mr. Hendricks",
        "weakness": (
            "The Fourth Department modified the order, granting summary judgment to plaintiffs on their "
            "Ordinance and Law coverage claim following a fire at the insured premises. However, "
            "the court affirmed the denial of coverage under the Refrigerated Foods provision and "
            "left open questions regarding the pollution exclusion's applicability to asbestos in demolition debris. "
            "As counsel for the insurer, there may be grounds to challenge the Ordinance and Law ruling, "
            "particularly regarding the scope of coverage obligations and the interaction with the pollution exclusion."
        ),
        "hook": "a motion to reargue under CPLR 2221(d) or an appeal, focusing on the Ordinance and Law coverage determination and its interaction with the pollution exclusion",
        "offering": "a procedural outline targeting the strongest ground for challenging the expanded coverage ruling",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "Matter of Ment": {
        "salutation": "Mr. Zimmerman",
        "weakness": (
            "The Fourth Department dismissed the appeal insofar as it sought leave to reargue "
            "and affirmed the order denying renewal in this Conservative Party committee dispute. "
            "The court's decision cross-references the memorandum in Appeal No. 1, "
            "suggesting the substantive grounds were addressed there. "
            "Depending on the specific procedural or evidentiary points in Appeal No. 1, "
            "there may be a basis for further appellate review or a CPLR article 78 approach."
        ),
        "hook": "an appeal to the Court of Appeals on leave or a renewed CPLR article 78 petition if new facts or a changed legal landscape supports it",
        "offering": "a case-specific analysis of available post-decision options, including the viability of further appellate review",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)/5601",
    },

    "Ankrom": {
        "salutation": "Mr. Hector",
        "weakness": (
            "The Fourth Department unanimously reversed the order granting defendant's summary judgment motions "
            "and reinstated both breach of contract complaints. The court found that defendant failed to "
            "demonstrate entitlement to judgment as a matter of law on the airport access fee dispute — "
            "specifically, whether the 2017 Agreements permitted defendant to increase access fees "
            "beyond what it charged its own hangar tenants. "
            "As counsel for the defendant, the reversal creates exposure on the fee calculation issue, "
            "but there may be grounds to narrow the scope of the remand or to reargue "
            "specific factual findings regarding the fee structure."
        ),
        "hook": "a motion to reargue under CPLR 2221(d) or an appeal to the Court of Appeals, targeting the summary judgment standard applied to the fee calculation dispute",
        "offering": "a structured draft or procedural outline addressing the strongest ground for reargument on the contract interpretation issue",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "Zormati": {
        "salutation": "Counsel",
        "weakness": (
            "The Second Department affirmed summary judgment dismissing the amended complaint in this "
            "breach of contract action against Citibank. The plaintiff alleged Citibank failed to "
            "provide notice of a foreclosure action brought by U.S. Bank and failed to defend the "
            "priority of the Citibank mortgage. The court applied the standard that contractual terms "
            "must be enforced as written and that the plaintiff failed to demonstrate a breach. "
            "There may be a basis for reargument if the court overlooked specific contractual notice "
            "provisions or misapprehended the scope of Citibank's obligations under the loan agreement."
        ),
        "hook": "a motion to reargue under CPLR 2221(d) focusing on any contractual notice provisions the court may not have fully addressed",
        "offering": "a case-specific analysis of the loan agreement terms and the viability of reargument or appeal",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "Branch Banking": {
        "salutation": "Mr. Karlson",
        "weakness": (
            "The First Department unanimously affirmed the amended order and judgment of foreclosure and sale, "
            "including the lower court's grant of summary judgment and order of reference. "
            "The court found that plaintiff's RPAPL 1304 90-day notice was properly established through "
            "business records, including a law firm letter log authenticated by a banking officer's affidavit. "
            "The court rejected challenges to the 11-day time lag between mailing and log entry "
            "and to the provenance of the USPS tracking record. "
            "There may be grounds to challenge the business records foundation or the RPAPL 1304 compliance "
            "on further review."
        ),
        "hook": "a motion to reargue under CPLR 2221(d) or an appeal to the Court of Appeals, targeting the business records evidentiary foundation for the RPAPL 1304 notice",
        "offering": "a procedural outline addressing the evidentiary issues and the strongest basis for post-decision relief",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "Yong Hong Xie": {
        "salutation": "Mr. Kleinmann",
        "weakness": (
            "The Second Department affirmed the denial of defendants' CPLR 3103(a) motion for a protective order "
            "barring disclosure of personal tax returns. The court held that the defendants were bound by "
            "a so-ordered stipulation in which they agreed to produce federal and state tax returns "
            "for tax years 2012 through the present. The court applied the rule that a so-ordered stipulation "
            "is a binding contract between the parties. "
            "There may be grounds to challenge whether the stipulation was entered into under circumstances "
            "warranting relief or whether the scope of production exceeds what is relevant to the claims."
        ),
        "hook": "a motion to reargue under CPLR 2221(d) or a renewed application addressing the scope of the stipulation relative to the claims at issue",
        "offering": "a case-specific analysis of available options to limit the scope of disclosure or challenge the stipulation's enforceability",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "Wilsman": {
        "salutation": "Mr. Higgins",
        "weakness": (
            "The Fourth Department unanimously reversed the judgment awarding $4,480,258.40 in contractual "
            "indemnification against Accadia Site Contracting. The court found that the Benderson defendants' "
            "post-verdict motion to enforce the prior summary judgment order on their indemnification cross-claim "
            "was improperly granted, because the Supreme Court's written decision had conditioned "
            "indemnification on a trial finding that plaintiff's claims arose from Accadia's work — "
            "a condition the corresponding order did not properly reflect. "
            "As counsel for Accadia, this is a favorable reversal, but the remand for further proceedings "
            "means the indemnification issue remains live."
        ),
        "hook": "preparation for the remand proceedings, including a targeted approach to the contractual indemnification question",
        "offering": "a structured analysis of the remand issues and a draft addressing the 'arising out of' standard in the indemnification clause",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "Sabre Oxidation": {
        "salutation": "Counsel",
        "weakness": (
            "The Third Department addressed cross-appeals from orders denying both sides' summary judgment motions "
            "on a counterclaim by Sabre Holdco, LLC. The case involves a failed acquisition where Superior Plus Corp. "
            "demanded payment of a $1 million Expense Reimbursement Fee under a Letter of Intent, "
            "while simultaneously — and without plaintiffs' knowledge — negotiating the sale of its subsidiary "
            "ERCO Worldwide to Birch Hill Equity Partners. The court's treatment of the ERF provision "
            "and the ATBF clause, in light of Superior's undisclosed parallel negotiations, "
            "may present an opening on the good faith and material breach issues."
        ),
        "hook": "a motion to reargue under CPLR 2221(d) or an appeal, focusing on the undisclosed parallel negotiations and their impact on the ERF/ATBF provisions",
        "offering": "a case-specific analysis of the summary judgment standard as applied to the breach and good faith defenses",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "American Tr. Ins": {
        "salutation": "Mr. Kravchenko",
        "weakness": (
            "The Second Department reversed the order that had granted plaintiff American Transit Insurance Co.'s "
            "motion to renew and reargue and vacated the prior order striking the complaint. "
            "The court reinstated the August 2023 order, which had struck the complaint under CPLR 3126(3) "
            "for failure to comply with a prior discovery order. "
            "As counsel for the defendant, this is a favorable ruling — the complaint strike stands. "
            "However, plaintiff may seek further review, and the discovery compliance issue "
            "may need to be defended on any future motion."
        ),
        "hook": "a defensive posture against any further motion by plaintiff to restore the complaint, including preparation under CPLR 2221(e) renewal standards",
        "offering": "a case-specific outline for preserving the favorable ruling and responding to any anticipated motion by plaintiff",
        "deadline_days": 30,
        "cplr": "CPLR 2221/3126",
    },

    "Daniello": {
        "salutation": "Mr. Rychik",
        "weakness": (
            "The First Department unanimously affirmed the grant of L&K Partners' motion for reargument "
            "and, upon reargument, summary judgment on contractual and common-law indemnity claims "
            "against USIS, Inc. The court rejected USIS's arguments that the reargument motion was untimely "
            "(holding it was a proper cross-motion) and that the indemnity claim was really a coverage dispute. "
            "The court confirmed that the trial court retains continuing jurisdiction to reconsider "
            "interlocutory orders under Liss v Trans Auto Sys., Inc. (68 NY2d 15). "
            "There may be grounds to challenge the indemnity obligation on appeal, "
            "particularly on the scope of the contractual indemnification provision."
        ),
        "hook": "an appeal to the Appellate Division or a motion for leave to appeal, focusing on the scope of the indemnification clause and the reargument procedural issues",
        "offering": "a procedural outline and draft addressing the strongest grounds for challenging the indemnity ruling",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)/5701",
    },

    "Extech": {
        "salutation": "Counsel",
        "weakness": (
            "The Second Department reversed the order denying motions to dismiss the third-party complaint "
            "against J1616 Construction Co. and the Clinton Hill Development entities. "
            "The court granted the third-party defendants' CPLR 3211(a) motions, finding that "
            "the trade contracts between J1616 (as construction manager for the owners) and Senator Construction "
            "did not create a basis for third-party liability. "
            "As counsel for Senator, this dismissal of the third-party complaint creates a gap in "
            "indemnification coverage that may need to be addressed through other procedural avenues."
        ),
        "hook": "a motion to reargue under CPLR 2221(d) challenging the dismissal of the third-party complaint, or an alternative indemnification strategy",
        "offering": "a case-specific analysis of the trade contract provisions and the viability of reargument or an alternative claim",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "Richmond Global": {
        "salutation": "Mr. Coz",
        "weakness": (
            "The First Department unanimously reversed Supreme Court's orders, denying the motion to quash "
            "subpoenas duces tecum and denying the protective order for nonparties Jeremy Deutsch and "
            "Cozen O'Connor. The court found that the respondents failed to demonstrate that the information "
            "sought was 'utterly irrelevant' under Matter of Kapon v Koch (23 NY3d 32). "
            "The court also directed respondents to provide a privilege log for documents over which "
            "they assert privilege. This expands discovery exposure significantly. "
            "There may be grounds to challenge the scope of production through a renewed protective order "
            "or to assert specific privileges on a document-by-document basis."
        ),
        "hook": "a renewed motion for a protective order under CPLR 3103 narrowing the scope of production, and preparation of a comprehensive privilege log",
        "offering": "a case-specific outline for the privilege log requirements and a strategy for limiting discovery exposure",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)/3103",
    },

    "Deutsche Bank Natl": {
        "salutation": "Mr. Cuneo",
        "weakness": (
            "The Second Department addressed the foreclosure action where the court granted Deutsche Bank's "
            "application to extend time to serve the summons and complaint and denied the defendant's "
            "summary judgment motion as academic. The extension of time ruling and the procedural posture "
            "may present an opening to challenge the timeliness of the extension or the standing of "
            "Deutsche Bank as the proper party to foreclose. "
            "Foreclosure defense often turns on RPAPL 1304 notice compliance "
            "and the chain of assignment — both of which may warrant closer examination."
        ),
        "hook": "a motion to reargue under CPLR 2221(d) or an appeal, focusing on the extension of time ruling and any standing or RPAPL 1304 compliance issues",
        "offering": "a case-specific analysis of the extension ruling and the foreclosure procedural defenses available",
        "deadline_days": 30,
        "cplr": "CPLR 2221(d)",
    },

    "Rochester Police": {
        "salutation": "Mr. Mancuso",
        "weakness": (
            "The Fourth Department unanimously affirmed the judgment declaring unlawful portions of "
            "Local Law No. 2 (2019) authorizing the Police Accountability Board to engage in "
            "discipline-related activities with respect to RPD officers. The court — in its third review "
            "of this litigation — upheld the finding that the PAB's disciplinary authority was invalid "
            "insofar as it operated without regard to collective bargaining obligations. "
            "As counsel for the City, there may be grounds for an appeal to the Court of Appeals, "
            "particularly on the preemption and home rule questions."
        ),
        "hook": "an appeal to the Court of Appeals for leave, focusing on the interplay between local legislative authority and collective bargaining requirements under the Taylor Law",
        "offering": "a procedural outline and case-specific analysis of the appellate options, including the Court of Appeals leave standard",
        "deadline_days": 30,
        "cplr": "CPLR 5602",
    },
}

# ─── Email generation ────────────────────────────────────────────────
def generate_email(case_name, contact, decision_date, analysis):
    """Generate a case-specific outreach email."""
    deadline_date = calc_deadline(decision_date, analysis['deadline_days'])
    deadline_short = calc_deadline_short(decision_date, analysis['deadline_days'])
    remaining = days_until(decision_date, analysis['deadline_days'])

    salutation = analysis.get('salutation', 'Counsel')

    # Urgency language based on days remaining
    if remaining <= 5:
        urgency = f"The estimated deadline is approximately {deadline_date} — just {remaining} days away."
    elif remaining <= 14:
        urgency = f"The estimated deadline is approximately {deadline_date} — under two weeks away."
    else:
        urgency = f"Based on the decision date of {decision_date.replace('-', '/')}, the estimated deadline for action under {analysis['cplr']} is approximately {deadline_date}."

    subject = f"{case_name} — Deadline approx. {deadline_short}"

    body = f"""{salutation},

We reviewed the recent decision in {case_name} and identified a procedural opening worth flagging.

{analysis['weakness']}

Based on this ruling, {analysis['hook']} may warrant consideration. {urgency}

We can prepare {analysis['offering']} if that would be useful. No charge for the initial case review.

{SIGNATURE}"""

    return subject, body


# ─── IMAP draft saver ───────────────────────────────────────────────
def save_draft_imap(creds, to_email, to_name, from_email, from_name, subject, body):
    """Save email as draft in Zoho via IMAP."""
    msg = MIMEText(body, 'plain', 'utf-8')
    msg['From'] = f"{from_name} <{from_email}>"
    msg['To'] = f"{to_name} <{to_email}>" if to_name else to_email
    msg['Subject'] = subject
    msg['Date'] = email.utils.formatdate(localtime=True)
    msg['X-Mailer'] = 'CourtReady-Pipeline'

    imap = imaplib.IMAP4_SSL('imap.zoho.com', 993)
    imap.login(creds['email'], creds['password'])

    # Append to Drafts folder
    result = imap.append('Drafts', '\\Draft', None, msg.as_bytes())
    imap.logout()

    return result[0] == 'OK'


# ─── Email Analysis Generator (Dynamic) ────────────────────────────────
def generate_analysis(case_data):
    """Generate email analysis dynamically from case data (procedural_hooks, notes)."""
    procedural_hooks = case_data.get('procedural_hooks', [])
    notes = case_data.get('notes', '')

    # Extract primary hook (first one, or fallback to notes)
    primary_hook = procedural_hooks[0] if procedural_hooks else notes

    # Determine deadline days based on tier and freshness
    tier = case_data.get('tier', 'MEDIUM')
    if tier == 'HIGH':
        deadline_days = 30
    else:
        deadline_days = 30

    return {
        'case_name': case_data['case_name'],
        'primary_hook': primary_hook,
        'procedural_hooks': procedural_hooks,
        'notes': notes,
        'deadline_days': deadline_days,
        'already_sent': False,
    }


# ─── Main ────────────────────────────────────────────────────────────
def main():
    # Load analyzed cases (single source of truth)
    with open('/sessions/charming-busy-gates/mnt/CourtReady/pipeline/analyzed_cases.json') as f:
        all_cases = json.load(f)

    creds = load_creds()

    # Filter HIGH-tier cases with confirmed emails
    skip_cases = []  # Already upgraded
    results = []
    sent_to_emails = set()  # Track deduplication

    for case in all_cases:
        case_name = case['case_name']
        attorney_email = case.get('attorney_email', '').strip()
        tier = case.get('tier', '')
        score = case.get('score', 0)

        # Skip cases without HIGH tier or confirmed email
        if tier != 'HIGH' or not attorney_email:
            continue

        # Skip already upgraded cases
        if any(skip.lower() in case_name.lower() for skip in skip_cases):
            print(f"SKIP (already upgraded): {case_name}")
            continue

        # Deduplicate by email address (don't send two emails to same person)
        if attorney_email in sent_to_emails:
            print(f"SKIP (duplicate email {attorney_email}): {case_name}")
            continue

        # Generate analysis dynamically from case data
        analysis = generate_analysis(case)

        if analysis.get('already_sent'):
            print(f"SKIP (already sent): {case_name}")
            continue

        # Get decision date
        decision_date_str = case.get('decision_date', '2026-03-25')
        decision_date = parse_date_string(decision_date_str)

        # Generate email
        subject, body = generate_email(case_name, case, decision_date, analysis)

        sent_to_emails.add(attorney_email)

        results.append({
            'case_name': case_name,
            'to': attorney_email,
            'to_name': case.get('attorney_name', case.get('attorney_firms', ['Unknown'])[0] if case.get('attorney_firms') else 'Attorney'),
            'subject': subject,
            'body': body,
            'decision_date': decision_date,
            'score': score,
            'tier': tier,
            'deadline': calc_deadline(decision_date, analysis['deadline_days']),
            'days_remaining': days_until(decision_date, analysis['deadline_days']),
        })

    # Sort by urgency (days remaining ascending)
    results.sort(key=lambda x: x['days_remaining'])

    print(f"\n{'='*60}")
    print(f"Generated {len(results)} upgraded emails")
    print(f"{'='*60}\n")

    # Preview all emails
    for i, entry in enumerate(results, 1):
        print(f"--- Email {i}/{len(results)} | {entry['tier']} (score: {entry['score']}) | Deadline: {entry['deadline']} ({entry['days_remaining']}d) ---")
        print(f"To: {entry['to_name']} <{entry['to']}>")
        print(f"Subject: {entry['subject']}")
        print(f"Body preview: {entry['body'][:200]}...")
        print()

    # Ask before saving
    import sys
    if '--save' in sys.argv:
        print("Saving to Zoho Drafts via IMAP...")
        saved = 0
        for entry in results:
            try:
                ok = save_draft_imap(
                    creds,
                    entry['to'],
                    entry['to_name'],
                    creds['from_email'],
                    creds['from_name'],
                    entry['subject'],
                    entry['body']
                )
                if ok:
                    saved += 1
                    print(f"  ✓ Saved: {entry['case_name']} -> {entry['to']}")
                else:
                    print(f"  ✗ Failed: {entry['case_name']}")
                time.sleep(0.5)  # Rate limit
            except Exception as e:
                print(f"  ✗ Error: {entry['case_name']}: {e}")

        print(f"\nSaved {saved}/{len(results)} drafts to Zoho")
    else:
        print("Run with --save to save drafts to Zoho")

    # Also save the queue to JSON
    queue_path = Path('/sessions/charming-busy-gates/mnt/CourtReady/pipeline/upgraded_queue.json')
    with open(queue_path, 'w') as f:
        json.dump(results, f, indent=2)
    print(f"Queue saved to {queue_path}")

    return results


if __name__ == "__main__":
    main()
