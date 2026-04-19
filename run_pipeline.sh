#!/bin/bash
# CourtReady LitigationDesk — Master Pipeline Runner
# Usage:
#   ./run_pipeline.sh                    # preview mode (no sends)
#   ./run_pipeline.sh --send             # full run with sends
#   ./run_pipeline.sh --send --top 3     # send top 3 only
#   ./run_pipeline.sh --days 14          # scrape last 14 days

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_DIR="${SCRIPT_DIR}/data"
DAYS="${DAYS:-7}"
SEND_FLAG=""
TOP_FLAG=""

# Parse args
while [[ $# -gt 0 ]]; do
    case "$1" in
        --send) SEND_FLAG="--send" ;;
        --days) DAYS="$2"; shift ;;
        --top) TOP_FLAG="--top $2"; shift ;;
        *) echo "Unknown arg: $1"; exit 1 ;;
    esac
    shift
done

mkdir -p "$DATA_DIR"

echo "=========================================="
echo "LitigationDesk Pipeline — $(date '+%Y-%m-%d %H:%M')"
echo "Scraping: last ${DAYS} days"
echo "Mode: ${SEND_FLAG:-preview}"
echo "=========================================="

# Step 1: Scrape (if scraper exists on host)
SCRAPER="${SCRIPT_DIR}/../ny_courtlistener_scraper.py"
if [[ -f "$SCRAPER" ]]; then
    echo "[1/4] Scraping court decisions..."
    python3 "$SCRAPER" --days "$DAYS" --output "${DATA_DIR}/raw_decisions.json"
else
    echo "[1/4] Scraper not found at $SCRAPER — skipping"
    echo "       Using existing data if available"
fi

# Step 2: Analyze (if analyzer exists)
ANALYZER="${SCRIPT_DIR}/../qwen_pipeline.py"
if [[ -f "$ANALYZER" ]] && [[ -f "${DATA_DIR}/raw_decisions.json" ]]; then
    echo "[2/4] Analyzing cases..."
    python3 "$ANALYZER" --input "${DATA_DIR}/raw_decisions.json" --output "${DATA_DIR}/analyzed_cases.json"
else
    echo "[2/4] Analyzer not found or no raw data — skipping"
fi

# Step 3: Generate outreach
ANALYZED="${DATA_DIR}/analyzed_cases.json"
if [[ -f "$ANALYZED" ]]; then
    echo "[3/4] Generating outreach emails..."
    python3 "${SCRIPT_DIR}/outreach_generator.py" --input "$ANALYZED" --output "${DATA_DIR}/send_queue.json" $TOP_FLAG
else
    echo "[3/4] No analyzed cases found — skipping"
    exit 1
fi

# Step 4: Send (or preview)
QUEUE="${DATA_DIR}/send_queue.json"
if [[ -f "$QUEUE" ]]; then
    if [[ -n "$SEND_FLAG" ]]; then
        echo "[4/4] Sending emails..."
        python3 "${SCRIPT_DIR}/send_engine.py" --queue "$QUEUE" $SEND_FLAG $TOP_FLAG
    else
        echo "[4/4] Preview mode — not sending"
        python3 "${SCRIPT_DIR}/send_engine.py" --queue "$QUEUE" --preview $TOP_FLAG
    fi
else
    echo "[4/4] No send queue found"
fi

echo ""
echo "Pipeline complete — $(date '+%H:%M')"
