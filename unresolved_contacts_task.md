# Scheduled Task: unresolved-attorney-contacts

**Task ID:** `unresolved-attorney-contacts`
**Schedule:** Weekdays at 9:00 AM (Mon–Fri)
**Description:** After the daily decision pull, email Grant a list of HIGH/MEDIUM leads with no confirmed attorney email.

---

## Prompt (copy this verbatim when registering the task)

You are running the CourtReady LitigationDesk unresolved-contacts report. Your job is to scan the analyzed cases pipeline, find any HIGH or MEDIUM tier leads that are missing a confirmed attorney email, and send Grant a formatted summary email.

### 1. Locate the pipeline directory

Find analyzed_cases.json at a path matching `/sessions/*/mnt/pipeline/analyzed_cases.json` — take the first match:

```python
import glob
matches = glob.glob('/sessions/*/mnt/pipeline/analyzed_cases.json')
path = matches[0]
pipeline_dir = path.rsplit('/', 1)[0]
```

### 2. Load and filter cases

Read analyzed_cases.json. Also read lead_tracker.json from the same directory.
Build a set of excluded emails from lead_tracker.json's `killed` and `bounced` lists.

Filter analyzed_cases.json for cases where ALL of the following are true:
- `tier` is "HIGH" or "MEDIUM"
- `attorney_email` is empty string, null, or missing
- The case's attorney_email is NOT in the killed/bounced exclusion set

### 3. Format the report

Build a plain-text table:

```
Name                                 | Firm                            | Citation                | Index No.
-------------------------------------|-------------------------------|-------------------------|----------
Dennise E. Mejia                     | O'Toole Scrivo, LLC           | 2026 NY Slip Op 02202   | 21334/16
```

- "Name" = individual attorney name if known from `attorney_firms`, else firm name
- "Firm" = firm from `attorney_firms` (first entry, or the losing-side firm if identifiable)
- "Citation" = `citation` field
- "Index No." = `slip_op_num` field
- Sort: HIGH tier first, then by `score` descending
- Skip cases where `attorney_firms` is empty or None

If there are NO unresolved contacts, send a brief "all clear" email.

### 4. Send via Zoho SMTP

Credentials:
- SMTP: smtp.zoho.com port 587 (STARTTLS)
- Login: litigation@degrafglobal.com
- Password: NXpcs9Nqxnx3
- From: litigation@degrafglobal.com
- To: grantdegraf@gmail.com
- Reply-To: grantdegraf@gmail.com
- Subject: `CourtReady — Unresolved Contacts (N leads)` where N = count

Email body:

```
CourtReady LitigationDesk — Unresolved Contacts Report
Generated: [today's date]

The following HIGH/MEDIUM leads have no confirmed attorney email on file.
Please research and reply with contact details so they can be added to the pipeline.

[formatted table]

---
Total unresolved: N  |  HIGH: X  |  MEDIUM: Y

To update a lead, start a Cowork session and say:
  "Add email [address] for [case name]"

CourtReady LLC — automated pipeline report
```

### 5. Log the run

Append to `{pipeline_dir}/send_log.json`:
```json
{"timestamp": "...", "type": "unresolved_contacts_report", "unresolved_count": N, "status": "sent"}
```

---

## How to register this task

Start a fresh Cowork chat and say:

> "Please register the unresolved-attorney-contacts scheduled task from the file unresolved_contacts_task.md in my pipeline folder. Run it weekdays at 9am."
