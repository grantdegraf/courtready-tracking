# CourtReady — Attorney Email Enrichment Workflow

## Overview

When newly scraped cases have no `attorney_email`, the pipeline follows this process:

1. **Web research** — search for the firm's domain and derive the email pattern  
   (e.g. `first.last@firmname.com` or `first@firmname.com`)
2. **Populate `analyzed_cases.json`** — write `attorney_email` for every case where  
   an address was found
3. **Generate outreach** — run `outreach_generator.py` → `send_queue.json` / Zoho drafts
4. **Manual resolution** — for cases where no email was found, send Grant the  
   **Unresolved Contacts Report** (see `unresolved_contacts_task.md`) so he can  
   supply the missing addresses

## Replacing Apollo

**Apollo is NOT used in this workflow.**  
Apollo's `people/match` and `people/bulk_match` endpoints require a paid plan and are  
unavailable. The manual-resolution email (step 4) replaces Apollo enrichment.

## Adding a missing email later

When Grant replies with an address, start a Cowork session and say:

> "Add email [address] for [case name or slip_op_num]"

This updates `analyzed_cases.json` → re-run `outreach_generator.py` → add draft to Zoho.

## Unresolved contacts scheduled task

The `unresolved-attorney-contacts` scheduled task (weekdays 9 AM) automatically  
emails Grant a table of any HIGH/MEDIUM leads still missing a confirmed email.  
See `unresolved_contacts_task.md` for the full prompt.
