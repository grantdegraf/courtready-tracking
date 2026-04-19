---
name: contact-report
description: >
  Generate and email a CourtReady contact report. Reads analyzed_cases.json, 
  lists all cases with a confirmed attorney_email (name, firm, citation, case name), 
  and sends a Gmail draft to grantdegraf@gmail.com. 
  Trigger with: "send me the contact list", "email contact report", "list resolved contacts", 
  "what emails do we have", "contact report".
---

# CourtReady Contact Report Skill

This skill reads the CourtReady pipeline data and emails Grant a formatted table of all 
attorney contacts where an email has been confirmed.

## Step 1 — Find the pipeline file

The pipeline data lives at one of these locations (check in order):
1. `/sessions/<current-session>/mnt/Claude/Projects/CourtReady/pipeline/analyzed_cases.json`
   - Look for the mounted Claude folder: `ls /sessions/<current-session>/mnt/` and find the `Claude` directory.
2. If not found, call `mcp__cowork__request_cowork_directory` with path `/Users/grantdegraf/Documents/Claude` to mount it.

## Step 2 — Build the contact list

Read `analyzed_cases.json` and extract all records where `attorney_email` is non-empty/non-null.

For each resolved case collect:
- `attorney_name` — from `attorney_name` field or first entry in `attorney_firms[].attorney_name`
- `firm` — from `attorney_firms[0].firm` 
- `case_name` — from `case_name` field
- `citation` — from `citation` field
- `attorney_email` — the confirmed email address
- `tier` — HIGH or MEDIUM
- `ruling_direction` — reversed / affirmed / etc.

Sort by tier (HIGH first), then by decision_date descending.

## Step 3 — Create Gmail draft

Call `gmail_create_draft` with:
- `to`: grantdegraf@gmail.com
- `subject`: `CourtReady Contact List — N resolved contacts as of DATE`
- `contentType`: `text/html`
- `body`: An HTML table with columns:
  - Attorney Name
  - Firm
  - Case Name
  - Citation
  - Email
  - Tier

Use this HTML template:

```html
<html><body>
<p>Hi Grant,</p>
<p>Here are all <strong>N</strong> CourtReady attorney contacts with confirmed emails as of DATE.</p>

<table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse; font-family:Arial, sans-serif; font-size:13px;">
  <thead style="background:#f0f0f0;">
    <tr>
      <th>Attorney</th>
      <th>Firm</th>
      <th>Case Name</th>
      <th>Citation</th>
      <th>Email</th>
      <th>Tier</th>
    </tr>
  </thead>
  <tbody>
    <!-- one <tr> per resolved contact -->
  </tbody>
</table>

<p style="margin-top:16px;"><strong>Total pipeline:</strong> X cases | <strong>Resolved:</strong> N | <strong>Still unresolved:</strong> X-N</p>
<p>— CourtReady Pipeline</p>
</body></html>
```

## Step 4 — Report

After sending the draft, respond to Grant with:
- Confirmation that the draft was created and a link to it in Gmail
- The total count of resolved contacts included
- A brief plain-text version of the table for quick reference in the conversation

## Constraints
- Do NOT send the email — only create a draft. Grant reviews and sends manually.
- Include ALL resolved contacts, not just today's new ones.
- If no contacts have emails yet, report that and suggest running the `unresolved-attorney-contacts` task.
- **NO APOLLO** — Never use Apollo, Hunter.io, RocketReach, ZoomInfo, or any enrichment tool. See `CLAUDE.md` in the pipeline root for the full global rules.
- Any contacts that remain unresolved must be listed in the report for Grant to handle manually.
