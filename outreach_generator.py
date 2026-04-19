#!/usr/bin/env python3
"""
CourtReady LitigationDesk — Outreach Email Generator
Generates case-specific outreach emails from analyzed court decisions.

Template rules (20-point style guide, April 2026):
  - One email, one procedural thesis
  - Plain-English consequence before procedure
  - 95–130 words in body
  - Use surname salutation where available
  - "gratis" not "no charge"
  - Single CTA only
  - No raw research notes in prose
  - No Court of Appeals language unless genuinely warranted
  - Hedge once, not repeatedly
  - Restrained subject line: "[Case] — possible post-decision issue"

Usage:
  python3 outreach_generator.py --input analyzed_cases.json --output send_queue.json
  python3 outreach_generator.py --input analyzed_cases.json --preview
"""

import json
import sys
import argparse
import re
from datetime import datetime
from pathlib import Path

# ── Brand constants ───────────────────────────────────────────────────────────
FROM_NAME  = "Grant de Graf"
FROM_EMAIL = "litigation@courtready.net"
PHONE      = "212-444-1813"
WEBSITE    = "www.courtready.net"

SIGNATURE = (
    f"\nGrant de Graf\n"
    f"CourtReady\n"
    f"{PHONE}\n"
    f"{WEBSITE}\n\n"
    f"CourtReady provides litigation document preparation and research support only. "
    f"It is not a law firm and does not provide legal advice or legal representation. "
    f"No attorney-client relationship is created by this message."
)


# ── Helper: extract surname ───────────────────────────────────────────────────
def get_surname(attorney_name: str) -> str:
    if not attorney_name:
        return ""
    parts = attorney_name.strip().split()
    if not parts:
        return ""
    # Strip trailing punctuation (e.g. "Jr." → leave, "Esq." → drop)
    return parts[-1].rstrip(".,")


def salutation(attorney_name: str) -> str:
    surname = get_surname(attorney_name)
    if surname and len(surname) > 1:
        return f"Dear {surname},"
    return "Counsel,"


# ── Helper: primary case type from keywords ───────────────────────────────────
def case_type(keywords: list) -> str:
    kw = " ".join(k.lower() for k in keywords)
    if "labor law" in kw:
        return "labor_law"
    if "foreclosure" in kw or "mortgage" in kw:
        return "foreclosure"
    if "insurance" in kw or "coverage" in kw:
        return "insurance"
    if "matrimonial" in kw or "divorce" in kw or "equitable distribution" in kw:
        return "matrimonial"
    if "landlord" in kw or "tenant" in kw or "lease" in kw or "rent" in kw:
        return "landlord_tenant"
    if "employment" in kw or "discrimination" in kw or "wage" in kw:
        return "employment"
    if "contract" in kw or "breach" in kw:
        return "contract"
    if "personal injury" in kw or "negligence" in kw or "slip" in kw:
        return "personal_injury"
    if "real estate" in kw or "property" in kw or "title" in kw:
        return "real_estate"
    if "construction" in kw:
        return "construction"
    return "general"


# ── Core: who lost? ───────────────────────────────────────────────────────────
def client_lost(ruling_direction: str, role: str) -> bool:
    rd, r = ruling_direction.lower(), role.lower()
    return (
        (rd == "affirmed"  and r == "appellant") or
        (rd == "reversed"  and r == "respondent") or
        (rd == "dismissed" and r == "appellant")
    )


def client_won(ruling_direction: str, role: str) -> bool:
    rd, r = ruling_direction.lower(), role.lower()
    return (
        (rd == "reversed"  and r == "appellant") or
        (rd == "affirmed"  and r == "respondent")
    )


# ── Sentence 2: plain-English consequence ────────────────────────────────────
def consequence_sentence(ruling_direction: str, role: str, ctype: str) -> str:
    rd = ruling_direction.lower()

    if rd == "unknown":
        return ("The ruling appears to leave a defined post-decision issue "
                "worth prompt attention.")

    if client_lost(rd, role):
        if rd == "affirmed":
            if ctype == "labor_law":
                return ("The ruling appears to affirm the decision below on the Labor Law claim, "
                        "leaving the matter in an adverse posture for your client.")
            if ctype == "foreclosure":
                return ("The ruling appears to affirm the foreclosure judgment, "
                        "leaving your client's position unchanged against the lender.")
            if ctype == "insurance":
                return ("The ruling appears to affirm the coverage determination below, "
                        "leaving your client's position in the dispute unchanged.")
            if ctype == "employment":
                return ("The ruling appears to affirm the decision below, leaving the "
                        "employment claims in an adverse posture for your client.")
            if ctype == "matrimonial":
                return ("The ruling appears to affirm the matrimonial determination below, "
                        "leaving your client's position unchanged.")
            if ctype == "contract":
                return ("The ruling appears to affirm the judgment below on the contract "
                        "claims, leaving your client's position unchanged.")
            return ("The ruling appears to affirm the decision below against your client, "
                    "leaving the matter in its current posture.")

        if rd == "reversed":
            if ctype == "labor_law":
                return ("The reversal appears to establish liability against your client "
                        "under the Labor Law, with the matter likely moving toward a "
                        "damages determination.")
            if ctype == "foreclosure":
                return ("The reversal appears to shift the foreclosure matter against your "
                        "client, potentially reopening issues at the Supreme Court level.")
            if ctype == "insurance":
                return ("The reversal appears to shift the coverage determination against "
                        "your client, with the matter likely returning to the trial court.")
            return ("The reversal appears to shift the matter against your client, "
                    "with the case moving toward further proceedings below.")

        if rd == "dismissed":
            return ("The dismissal appears to leave the lower court ruling in place "
                    "against your client.")

    if client_won(rd, role):
        if rd == "reversed":
            return ("The reversal appears to resolve the primary issue in your client's "
                    "favor. That said, remand questions, remaining claims, or any "
                    "cross-appeal issue may still warrant a prompt look at the record.")
        return ("The ruling appears to resolve the primary issue in your client's favor. "
                "Even so, ancillary issues—fee applications, remand posture, or any "
                "preserved cross-appeal question—may be worth a brief assessment "
                "before the matter moves to the next stage.")

    return ("The ruling appears to leave a defined post-decision issue "
            "worth prompt attention.")


# ── Sentence 3: single procedural path ──────────────────────────────────────
def procedural_sentence(ruling_direction: str, role: str, ctype: str) -> str:
    rd = ruling_direction.lower()

    if rd == "unknown":
        return ("Depending on the record and service posture, the immediate point "
                "to assess may be whether there is any narrow basis for a "
                "reconsideration application—or whether the stronger course is to "
                "preserve the issue for the next stage. Timing may matter, "
                "particularly if notice of entry has been served.")

    if client_lost(rd, role):
        if rd == "affirmed":
            return ("Depending on the record and service posture, the immediate point "
                    "to assess may be whether there is a narrow basis for reargument "
                    "under CPLR 2221(d)—particularly whether a controlling point of "
                    "law or fact was overlooked or misapprehended.")
        if rd == "reversed":
            if ctype in ("labor_law", "construction"):
                return ("Depending on the record, the immediate point to assess may "
                        "be the damages-stage posture and whether any preservation or "
                        "procedural issues arise on remand.")
            return ("Depending on the record, the immediate point to assess may be "
                    "whether any remand issue or cross-appeal angle remains open, or "
                    "whether trial-stage positioning is the more urgent focus.")
        if rd == "dismissed":
            return ("Depending on the record, the immediate point to assess may be "
                    "whether there is a viable basis for reinstatement or any preserved "
                    "issue worth pursuing at the next stage.")

    if client_won(rd, role):
        return ("Depending on the record, the immediate point to assess may be whether "
                "any remand issue, fee application, or ancillary claim requires prompt "
                "attention—particularly if deadlines or notice of entry considerations "
                "are already in play.")

    return ("Depending on the record and service posture, the immediate point "
            "to assess may be whether there is a narrow basis for a reconsideration "
            "application or whether the better course is to preserve the issue "
            "for the next stage.")


# ── Subject line ─────────────────────────────────────────────────────────────
def generate_subject(case: dict, strong: bool = False) -> str:
    name = case.get("case_name", case.get("caption", "")).strip()
    if len(name) > 60:
        # Shorten: keep both parties but trim
        parts = re.split(r" v\.? ", name, maxsplit=1)
        if len(parts) == 2:
            name = f"{parts[0][:28].strip()} v. {parts[1][:28].strip()}"
    suffix = "possible post-decision filing angle" if strong else "possible post-decision issue"
    return f"{name} \u2014 {suffix}"


# ── Full body ─────────────────────────────────────────────────────────────────
def generate_body(case: dict) -> str:
    name       = case.get("case_name", case.get("caption", "")).strip()
    atty_name  = case.get("attorney_name", "")
    rd         = case.get("ruling_direction", "unknown").lower()
    keywords   = case.get("keywords", [])
    score      = case.get("score", 0)

    afs  = case.get("attorney_firms", [])
    role = afs[0].get("role", "appellant") if afs and isinstance(afs[0], dict) else "appellant"

    ctype  = case_type(keywords)
    strong = score >= 85  # use slightly stronger variant for highest-score cases

    greeting    = salutation(atty_name)
    consequence = consequence_sentence(rd, role, ctype)
    procedural  = procedural_sentence(rd, role, ctype)

    # Timing line: use only one, only if grounded (reargument and affirmed → timing is real)
    timing = ""
    if rd in ("affirmed", "dismissed") and client_lost(rd, role):
        timing = " Timing may matter, particularly if notice of entry has been served."
    elif rd == "reversed" and client_lost(rd, role):
        timing = " Timing may matter if remand deadlines or preservation steps are triggered."

    body = (
        f"{greeting}\n\n"
        f"I reviewed the recent decision in {name}.\n\n"
        f"{consequence}\n\n"
        f"{procedural}{timing}\n\n"
        f"I can send a short gratis procedural note identifying the strongest "
        f"available next step and the main timing considerations."
        f"{SIGNATURE}"
    )

    return body


# ── Process cases ─────────────────────────────────────────────────────────────
def process_cases(cases: list) -> list:
    queue = []
    seen_emails = set()

    for case in cases:
        email = case.get("attorney_email", case.get("email", "")).strip()
        if not email:
            continue
        if email.lower() in seen_emails:
            continue
        seen_emails.add(email.lower())

        rd     = case.get("ruling_direction", "unknown").lower()
        afs    = case.get("attorney_firms", [])
        role   = afs[0].get("role", "appellant") if afs and isinstance(afs[0], dict) else "appellant"
        score  = case.get("score", case.get("priority_score", 0))
        strong = score >= 85

        entry = {
            "to":         email,
            "to_name":    case.get("attorney_name", ""),
            "from_email": FROM_EMAIL,
            "from_name":  FROM_NAME,
            "subject":    generate_subject(case, strong=strong),
            "body":       generate_body(case),
            "case_ref":   case.get("case_name", case.get("caption", "")),
            "score":      score,
            "tier":       case.get("tier", "MEDIUM"),
            "ruling_direction": rd,
            "role":       role,
            "generated_at": datetime.now().isoformat(),
            "sent":       False,
        }
        queue.append(entry)

    queue.sort(key=lambda x: x.get("score", 0), reverse=True)
    return queue


# ── Word count check ──────────────────────────────────────────────────────────
def body_word_count(body: str) -> int:
    # Count words before signature (stop at "Grant de Graf")
    pre_sig = body.split("Grant de Graf")[0]
    return len(pre_sig.split())


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Generate outreach emails from analyzed cases")
    parser.add_argument("--input",   required=True, help="Path to analyzed_cases.json")
    parser.add_argument("--output",  default="send_queue.json")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--top",     type=int, default=0)
    parser.add_argument("--check-length", action="store_true",
                        help="Print word counts for all generated emails")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Error: {input_path} not found")
        sys.exit(1)

    cases = json.loads(input_path.read_text())
    if isinstance(cases, dict):
        cases = cases.get("cases", cases.get("results", [cases]))

    print(f"Loaded {len(cases)} cases")
    queue = process_cases(cases)
    if args.top > 0:
        queue = queue[:args.top]
    print(f"Generated {len(queue)} emails")

    if args.check_length:
        print("\nWord counts (target 95–130):")
        for e in queue:
            wc = body_word_count(e["body"])
            flag = "⚠" if wc < 80 or wc > 150 else " "
            print(f"  {flag} {wc:3d}  {e['to'][:38]:38s}  {e['case_ref'][:40]}")
        return queue

    if args.preview:
        for i, e in enumerate(queue, 1):
            print(f"\n{'='*65}")
            print(f"  {i}/{len(queue)}  [{e['tier']}]  score={e['score']}")
            print(f"  To: {e['to_name']} <{e['to']}>")
            print(f"  Subject: {e['subject']}")
            print(f"{'='*65}")
            print(e["body"])
    else:
        output_path = Path(args.output)
        output_path.write_text(json.dumps(queue, indent=2))
        print(f"Written to {output_path}")

    return queue


if __name__ == "__main__":
    main()
