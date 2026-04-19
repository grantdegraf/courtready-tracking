#!/bin/bash
# CourtReady Pipeline Runner
# Usage: ./run.sh [command]
#
# Commands:
#   scrape        Pull new leads (NY Appellate + 2nd Circuit + NYSCEF)
#   generate      Generate outreach emails from scored leads → send_queue.json
#   followups     Generate [F2] follow-up drafts in Zoho for all sent-once leads
#   draft-new     Scrape + generate + save new outreach to Zoho as drafts
#   send-new      Send new first-outreach drafts from Zoho (interactive)
#   send-f2       Send [F2] follow-up drafts from Zoho (interactive)
#   send-all      Send every draft in Zoho (interactive)
#   dry-run       Preview Zoho drafts — no sending
#   status        Show pipeline status (lead counts, last run)
#   full          Full pipeline: scrape → generate → send new (interactive)
#   auto-f2       Non-interactive [F2] send (for scheduled tasks)

set -euo pipefail

PIPELINE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PIPELINE"

LOG="$PIPELINE/run_log.txt"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

log() {
  echo "$1"
  echo "[$TIMESTAMP] $1" >> "$LOG"
}

require_python() {
  if ! command -v python3 &>/dev/null; then
    echo "✗ python3 not found. Install Python 3.9+ and retry."
    exit 1
  fi
}

# ─── Commands ────────────────────────────────────────────────────────────────

cmd_scrape() {
  log "=== SCRAPE: Pulling new leads ==="

  log "→ NY Appellate (CourtListener, last 14 days)..."
  python3 courtlistener.py search --days 14 --append analyzed_cases.json

  log "→ 2nd Circuit federal (CourtListener, last 30 days)..."
  python3 ca2_scraper.py --days 30 --append analyzed_cases.json

  log "→ NYSCEF trial court (last 14 days)..."
  log "  Note: NYSCEF must be run from your local IP. If this fails, use --csv or Trellis."
  python3 nyscef_scraper.py --days 14 --append analyzed_cases.json || \
    log "  ⚠ NYSCEF scrape failed (expected in cloud/VPN). Use: ./run.sh scrape-nyscef-csv FILE.csv"

  log "✓ Scrape complete."
}

cmd_scrape_nyscef_csv() {
  CSV_FILE="${1:-}"
  if [ -z "$CSV_FILE" ]; then
    echo "Usage: ./run.sh scrape-nyscef-csv path/to/export.csv"
    echo ""
    echo "Export from: https://iapps.courts.state.ny.us/nyscef/DocumentSearch"
    echo "  Doc Type: Order | Keyword: reargue denied | Date range: last 30 days"
    exit 1
  fi
  log "→ Importing NYSCEF CSV: $CSV_FILE"
  python3 nyscef_scraper.py --csv "$CSV_FILE" --append analyzed_cases.json
}

cmd_generate() {
  log "=== GENERATE: Building outreach emails ==="
  if [ ! -f analyzed_cases.json ]; then
    echo "✗ analyzed_cases.json not found. Run ./run.sh scrape first."
    exit 1
  fi
  python3 outreach_generator.py \
    --input analyzed_cases.json \
    --output send_queue.json
  log "✓ send_queue.json written."
  echo ""
  echo "Next step: review send_queue.json, then run ./run.sh send-new"
}

cmd_followups() {
  log "=== FOLLOWUPS: Generating [F2] drafts in Zoho ==="
  python3 generate_followups.py
  log "✓ [F2] drafts saved to Zoho."
}

cmd_draft_new() {
  log "=== DRAFT-NEW: Scrape + generate + save to Zoho ==="
  cmd_scrape
  cmd_generate
  log "→ Saving outreach emails to Zoho as drafts..."
  # Save send_queue.json entries to Zoho IMAP
  python3 - <<'PYEOF'
import json, imaplib, time
from email.mime.text import MIMEText
from pathlib import Path

IMAP_HOST  = "imap.zoho.com"
IMAP_PORT  = 993
EMAIL_ADDR = "info@courtready.net"
PASSWORD   = "NXpcs9Nqxnx3"
QUEUE      = Path("send_queue.json")

if not QUEUE.exists():
    print("✗ send_queue.json not found")
    exit(1)

queue = json.loads(QUEUE.read_text())
unsent = [e for e in queue if not e.get("sent", False)]
print(f"Saving {len(unsent)} unsent emails to Zoho Drafts...")

imap = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
imap.login(EMAIL_ADDR, PASSWORD)
imap.select("Drafts")

saved = 0
for entry in unsent:
    msg = MIMEText(entry["body"], "plain")
    msg["From"] = f"Grant de Graf <{EMAIL_ADDR}>"
    msg["To"]   = entry["to"]
    msg["Subject"] = entry["subject"]
    msg["Reply-To"] = "info@courtready.net"
    result = imap.append("Drafts", None, None, msg.as_bytes())
    status = "✓" if result[0] == "OK" else "✗"
    print(f"  {status} {entry['to'][:40]:40s} | {entry['subject'][:50]}")
    if result[0] == "OK":
        saved += 1
    time.sleep(0.5)

imap.logout()
print(f"\n{saved}/{len(unsent)} drafts saved to Zoho.")
PYEOF
  log "✓ New outreach drafts ready in Zoho."
}

cmd_send_new() {
  log "=== SEND: New first-outreach ==="
  python3 send_drafts.py --batch new
}

cmd_send_f2() {
  log "=== SEND: [F2] follow-ups ==="
  python3 send_drafts.py --batch F2
}

cmd_send_all() {
  log "=== SEND: All Zoho drafts ==="
  python3 send_drafts.py
}

cmd_dry_run() {
  log "=== DRY RUN: Previewing Zoho drafts ==="
  python3 send_drafts.py --dry-run
}

cmd_auto_f2() {
  # Non-interactive — for use by scheduled task
  log "=== AUTO-F2: Sending [F2] follow-ups (non-interactive) ==="
  python3 send_drafts.py --batch F2 --yes
  log "✓ Auto-F2 send complete."
}

cmd_status() {
  echo ""
  echo "── CourtReady Pipeline Status ──────────────────────────────"
  echo ""

  # Lead counts
  if [ -f analyzed_cases.json ]; then
    COUNT=$(python3 -c "import json; d=json.load(open('analyzed_cases.json')); print(len(d))")
    HIGH=$(python3 -c "import json; d=json.load(open('analyzed_cases.json')); print(sum(1 for x in d if x.get('tier')=='HIGH'))")
    MED=$(python3 -c "import json; d=json.load(open('analyzed_cases.json')); print(sum(1 for x in d if x.get('tier')=='MEDIUM'))")
    echo "  analyzed_cases.json : $COUNT leads ($HIGH HIGH, $MED MEDIUM)"
  else
    echo "  analyzed_cases.json : not found — run ./run.sh scrape"
  fi

  if [ -f send_queue.json ]; then
    UNSENT=$(python3 -c "import json; d=json.load(open('send_queue.json')); print(sum(1 for x in d if not x.get('sent')))")
    TOTAL=$(python3 -c "import json; d=json.load(open('send_queue.json')); print(len(d))")
    echo "  send_queue.json     : $TOTAL total, $UNSENT unsent"
  fi

  if [ -f lead_tracker.json ]; then
    python3 - <<'PYEOF'
import json
d = json.load(open("lead_tracker.json"))
s = d.get("summary", {})
print(f"  lead_tracker.json   : {s.get('total_active',0)} active leads")
print(f"    sent_once={s.get('sent_once',0)}  never_sent={s.get('never_sent',0)}  killed={s.get('killed',0)}  bounced={s.get('bounced',0)}")
PYEOF
  fi

  if [ -f send_log.json ]; then
    SENT=$(python3 -c "import json; d=json.load(open('send_log.json')); print(len([x for x in d if x.get('status')=='sent']))")
    LAST=$(python3 -c "import json; d=json.load(open('send_log.json')); print(d[-1]['timestamp'][:16] if d else 'never')")
    echo "  send_log.json       : $SENT emails sent | last: $LAST"
  fi

  echo ""
  if [ -f run_log.txt ]; then
    echo "  Last 3 run log entries:"
    tail -3 run_log.txt | sed 's/^/    /'
  fi
  echo "─────────────────────────────────────────────────────────────"
  echo ""
}

cmd_full() {
  cmd_scrape
  echo ""
  cmd_generate
  echo ""
  cmd_send_new
}

cmd_help() {
  cat <<EOF

CourtReady Pipeline Runner
══════════════════════════

  ./run.sh scrape                    Pull new leads from all sources
  ./run.sh scrape-nyscef-csv FILE    Import NYSCEF results from CSV
  ./run.sh generate                  Generate outreach emails → send_queue.json
  ./run.sh followups                 Generate [F2] follow-up drafts in Zoho
  ./run.sh draft-new                 Scrape + generate + save to Zoho as drafts
  ./run.sh send-new                  Send new first-outreach drafts (interactive)
  ./run.sh send-f2                   Send [F2] follow-up drafts (interactive)
  ./run.sh send-all                  Send all Zoho drafts (interactive)
  ./run.sh dry-run                   Preview Zoho drafts — no sending
  ./run.sh auto-f2                   Send [F2] without prompt (for scheduled tasks)
  ./run.sh status                    Show pipeline status and lead counts
  ./run.sh full                      Scrape → generate → send new (interactive)

Typical weekly workflow:
  1. ./run.sh scrape          ← pull this week's decisions
  2. ./run.sh draft-new       ← generate + save to Zoho
  3. Review drafts in Zoho
  4. ./run.sh send-new        ← send when ready
  5. ./run.sh send-f2         ← follow up on prior week's sent-once leads

EOF
}

# ─── Dispatch ────────────────────────────────────────────────────────────────

require_python

CMD="${1:-help}"

case "$CMD" in
  scrape)              cmd_scrape ;;
  scrape-nyscef-csv)   cmd_scrape_nyscef_csv "${2:-}" ;;
  generate)            cmd_generate ;;
  followups)           cmd_followups ;;
  draft-new)           cmd_draft_new ;;
  send-new)            cmd_send_new ;;
  send-f2)             cmd_send_f2 ;;
  send-all)            cmd_send_all ;;
  dry-run)             cmd_dry_run ;;
  auto-f2)             cmd_auto_f2 ;;
  status)              cmd_status ;;
  full)                cmd_full ;;
  help|--help|-h)      cmd_help ;;
  *)
    echo "Unknown command: $CMD"
    cmd_help
    exit 1
    ;;
esac
