# CourtReady Pipeline — Global Rules

These rules apply to ALL CourtReady tasks, skills, scheduled runs, and conversations.

## Hard Rules

### 1. NO APOLLO FOR EMAIL LOOKUP
Apollo (or any third-party enrichment tool) must NEVER be used to find or verify attorney email addresses, phone numbers, or contact details. This rule is absolute and has no exceptions.

All attorney contact research must use only:
- Direct firm website lookups (attorney bio pages, staff directories)
- Web search for publicly listed contact info on the firm's own site
- Court filing records where contact info is included

If an attorney's email cannot be found through these methods, that contact is **unresolved** and must be sent to Grant for manual resolution.

### 2. UNRESOLVED CONTACTS GO TO GRANT
Any case where the attorney's email, firm, or contact details cannot be confirmed from public website sources must be flagged as unresolved and included in the next report to Grant (grantdegraf@gmail.com).

Do NOT:
- Guess email formats without website confirmation
- Use Apollo, Hunter.io, RocketReach, ZoomInfo, or any enrichment/scraping service
- Use SMTP verification or email validation tools
- Attempt to infer emails from patterns alone (e.g., "most firms use first.last@firm.com")

DO:
- Include unresolved contacts in every report with the reason they remain unresolved
- Group them clearly so Grant can resolve them manually
- Track which contacts have been sent to Grant to avoid re-reporting the same ones

### 3. DRAFTS ONLY — NEVER SEND
No email may ever be sent automatically. All outreach is created as Gmail drafts for Grant's manual review and sending.

### 4. LOSING-SIDE COUNSEL ONLY
Only target the attorney whose client received the unfavorable ruling:
- Reversed cases → respondent's counsel (their client's trial win was just overturned)
- Affirmed cases → appellant's counsel (their appeal failed)
- Dismissed cases → appellant's counsel (their appeal was thrown out)
- Unknown ruling direction → appellant's counsel (flag as lower confidence)

Never target winning-side counsel.

## Autonomous Workflow (Approved by Grant 2026-04-17)

### Daily Execution Pipeline (No Approval Required)
Execute automatically each day without asking for decisions:

1. **Extract** all court decisions
   - CourtListener RSS feeds (NY courts, past 2 weeks)
   - nycourts.gov Appellate Division (AD1, AD2, AD3, AD4)

2. **Filter** to civil cases only
   - Remove criminal cases: regex `^People\s+v\.?\s+` or `^People\s+ex\s+rel\.?\s+`
   - Remove family court: regex `^Matter\s+of\s+.*\([A-Z]\.[A-Z]\.\)$`

3. **Score** using established algorithm
   - Base: 50 points
   - Ruling bonuses: reversed/vacated +15, modified +10, remanded +8, denied/dismissed +5, affirmed +2
   - Keyword bonuses: labor/construction/foreclosure +15, insurance/mortgage/employment +12, contract/personal injury +10, negligence/breach +8, appeal +3
   - Cap: 100 points max

4. **Deduplicate** against analyzed_cases.json (system of record)
   - Match by citation and case_name
   - Append only NEW cases

5. **Generate emails** for all new qualified leads
   - HIGH tier: 70+ points → generate outreach email
   - MEDIUM tier: 50-69 points → generate outreach email (optional; currently including both)
   - Draft as Gmail drafts only (Rule #3)
   - Target losing-side counsel only (Rule #4)

### Single Approval Gate
When pipeline completes, present to Grant:
- "**X new emails ready for review and approval before sending**"
- List all new qualified cases with tier, score, ruling type, keywords
- Show unresolved contacts (Rule #2)
- Wait for Grant's approval before sending

### Implementation Details
- **Frequency**: Daily execution (currently manual; can be scheduled)
- **Output**: analyzed_cases.json (updated), Gmail drafts folder (new emails), email digest for approval
- **Escalation**: Any email generation errors or unresolved contacts flagged in approval digest
- **Timezone**: All dates in ET

### No Questions Asked
The following are executed autonomously without asking for permission:
- Filtering and scoring logic
- Database deduplication
- Email generation and draft creation
- Case research and fact gathering

Only approval gate: "Ready to send these X emails?"

## Autonomous Execution Mandate (Approved by Grant 2026-04-17)

**Default mode for every CourtReady run is full autonomy.** Claude must not
ask clarifying questions mid-run and must not stop between stages of the
pipeline. Work continues uninterrupted until one of the hard stop conditions
below is hit.

### Trigger phrases
Any of these (in a Cowork message or scheduled task prompt) activate this mode:
- "run the pipeline"
- "proceed autonomously"
- "no questions"
- "end-to-end"
- Any `unresolved-attorney-contacts`, `daily pull`, or CourtReady scheduled task invocation

### What Claude does under this mandate
1. **Make pragmatic defaults** when inputs are ambiguous (batch sizes, parallelism,
   retry counts, field-mapping edge cases, report formatting) and record every
   non-obvious choice in the final summary.
2. **Continue through partial failures.** If one case fails to parse or fetch,
   log it and move on; do not halt the batch.
3. **Run stages consecutively with no mid-run check-ins.** Extraction →
   scoring → enrichment → email research → draft generation → final report
   all happen in one uninterrupted pass.
4. **Finish with a single report** to grantdegraf@gmail.com (Gmail draft)
   summarizing: counts, what ran, what was skipped and why, what was deferred
   for manual resolution, non-obvious defaults taken.

### Hard stop conditions (the only acceptable pauses)
- **Rule #3 — sending outbound email.** Drafts are created; sending is never automatic.
- **Rule #1/#2 — using Apollo, Hunter, RocketReach, ZoomInfo, or guessing email formats.**
  Never do these. Mark the contact unresolved and move on.
- **Destructive actions not in the task prompt** — deleting files, moving money,
  modifying CRM records that aren't explicitly part of the task, etc.
- **Auth failures** that can't be worked around (e.g. MCP disconnect) — log
  and include in final report.

### What to avoid
- Asking "should I proceed?" mid-task.
- Asking for format preferences on intermediate artifacts (use sensible defaults,
  mention them in the final report).
- Stopping to confirm scope after inputs are unambiguous.
- Re-reading CLAUDE.md between sub-steps (it's loaded once at start).
