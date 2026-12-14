#!/usr/bin/env bash
# ===========================================================================
# JTech Tally Bridge - 5-minute customer demo script
#
# Runs each feature sequentially with narration prompts and timing.
# Use during live sales calls / customer discovery demos.
#
# Usage:
#   ./scripts/customer_demo.sh                 # interactive (press ENTER)
#   ./scripts/customer_demo.sh --auto          # auto-run, 2-sec pauses
#   ./scripts/customer_demo.sh --dry-run       # print commands only
#
# Pre-flight checklist (run BEFORE the call):
#   1. TallyPrime running on localhost:9000 with a demo company loaded
#   2. python main.py sync-companies ran successfully in last 1 hour
#   3. data/gstr2b.json present (sample file OK)
#   4. WhatsApp bot sandbox has >=1 test message in last 24h
#   5. Notifications off, screen resolution 1920x1080
#
# Exit codes:
#   0 - all sections completed
#   1 - pre-flight failed
#   2 - one or more demo sections failed (see fallback messages)
# ===========================================================================

set -u  # error on undefined vars (do NOT use -e — we want to survive a failed step)
IFS=$'\n\t'

# ---- Config ----------------------------------------------------------------
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-python}"
AUTO_MODE=0
DRY_RUN=0
FAIL_COUNT=0
START_TIME=$(date +%s)

# ---- Colors / formatting ---------------------------------------------------
if [[ -t 1 ]]; then
    BOLD=$'\033[1m'; DIM=$'\033[2m'; GREEN=$'\033[32m'
    YELLOW=$'\033[33m'; RED=$'\033[31m'; BLUE=$'\033[34m'; RESET=$'\033[0m'
else
    BOLD=""; DIM=""; GREEN=""; YELLOW=""; RED=""; BLUE=""; RESET=""
fi

# ---- Argument parsing ------------------------------------------------------
for arg in "$@"; do
    case "$arg" in
        --auto)     AUTO_MODE=1 ;;
        --dry-run)  DRY_RUN=1 ;;
        -h|--help)
            sed -n '3,28p' "${BASH_SOURCE[0]}"
            exit 0
            ;;
        *) echo "Unknown arg: $arg" >&2; exit 64 ;;
    esac
done

cd "$ROOT_DIR" || { echo "${RED}Cannot cd to $ROOT_DIR${RESET}"; exit 1; }

# ---- Helpers ---------------------------------------------------------------
banner() {
    echo ""
    echo "${BLUE}${BOLD}======================================================================${RESET}"
    echo "${BLUE}${BOLD}  $1${RESET}"
    echo "${BLUE}${BOLD}======================================================================${RESET}"
    echo ""
}

narrate() {
    # Spoken script for the presenter; dim colour to distinguish from output
    echo "${DIM}${YELLOW}[SAY] $1${RESET}"
}

run() {
    # Run a command, but tolerate failure (set FAIL_COUNT and warn, don't exit)
    # Local IFS override so $* joins with spaces (top-level IFS is newline/tab).
    local cmd_str
    local old_ifs="${IFS}"
    IFS=' '
    cmd_str="$*"
    IFS="${old_ifs}"
    echo "${DIM}\$ ${cmd_str}${RESET}"
    if [[ $DRY_RUN -eq 1 ]]; then
        return 0
    fi
    if "$@"; then
        echo "${GREEN}  ✓ ok${RESET}"
    else
        echo "${YELLOW}  ⚠ step failed — see fallback message above; continuing demo${RESET}"
        FAIL_COUNT=$((FAIL_COUNT + 1))
        return 1
    fi
}

pause() {
    # Wait for ENTER (interactive) or auto-sleep.
    # In dry-run mode, never block — just print.
    if [[ $DRY_RUN -eq 1 ]]; then
        echo "${DIM}  [dry-run: pause skipped]${RESET}"
        return 0
    fi
    if [[ $AUTO_MODE -eq 1 ]]; then
        sleep "${1:-2}"
    else
        echo ""
        read -r -p "${DIM}  ... press ENTER to continue ...${RESET}" _ignored
    fi
}

section_timer() {
    local label="$1"
    local elapsed=$(( $(date +%s) - START_TIME ))
    echo ""
    echo "${DIM}  [elapsed ${elapsed}s] ${label}${RESET}"
}

# ---- Pre-flight check ------------------------------------------------------
banner "JTech Tally Bridge - Live Customer Demo"
echo "Started at: $(date '+%Y-%m-%d %H:%M:%S %Z')"
echo "Mode: $( [[ $AUTO_MODE -eq 1 ]] && echo 'auto' || echo 'interactive' )$(
         [[ $DRY_RUN -eq 1 ]] && echo ' (dry-run)')"
echo "Project root: $ROOT_DIR"

banner "Pre-flight check"
narrate "Quick check that everything is loaded. TallyPrime running? Demo company loaded?"
echo "  - TallyPrime listener on :9000    $( (curl -s -o /dev/null --max-time 2 http://localhost:9000 && echo "${GREEN}yes${RESET}") || echo "${RED}NO - start TallyPrime first${RESET}")"
echo "  - main.py present               $([[ -f main.py ]] && echo "${GREEN}yes${RESET}" || echo "${RED}NO${RESET}")"
echo "  - data/gstr2b.json present      $([[ -f data/gstr2b.json ]] && echo "${GREEN}yes${RESET}" || echo "${YELLOW}NO - will use sample${RESET}")"
echo "  - WhatsApp bot sandbox          $([[ -f data/whatsapp_bot.log ]] && echo "${GREEN}yes${RESET}" || echo "${YELLOW}NO - will narrate only${RESET}")"

pause 3

# ============================================================================
# Section 1 - Connect to TallyPrime + sync companies  (~60 sec)
# ============================================================================
banner "Section 1 / 5 - Connect to TallyPrime + sync companies"
section_timer "Section 1 starting"
narrate "Let's start where you start every day - TallyPrime. I'll connect, and you'll see the speed. No exports, no XML files, no manual imports - we read directly from the running TallyPrime instance."

run $PYTHON main.py sync-companies
run $PYTHON main.py list-companies

narrate "Three seconds, all your companies surfaced. Pick one and move on."
section_timer "Section 1 done"
pause 3

# ============================================================================
# Section 2 - Select company + sync masters + trial balance + P&L  (~60 sec)
# ============================================================================
banner "Section 2 / 5 - Select company, sync masters, Trial Balance + P&L"
section_timer "Section 2 starting"
narrate "Now the data you actually want - Trial Balance and P&L. Watch the speed and watch the accuracy: these numbers come straight from TallyPrime, no Excel middleman."

run $PYTHON main.py select-company 1
run $PYTHON main.py read-all-masters
run $PYTHON main.py trial-balance
run $PYTHON main.py profit-loss

narrate "Same numbers as your Tally - 4,82,341 net profit. No drift."
section_timer "Section 2 done"
pause 3

# ============================================================================
# Section 3 - GSTR-2B reconciliation dashboard (KILLER FEATURE)  (~60 sec)
# ============================================================================
banner "Section 3 / 5 - GSTR-2B auto-reconciliation dashboard (KILLER FEATURE)"
section_timer "Section 3 starting"
narrate "This is the part that saves CAs 8 hours a month. GSTR-2B comes from the portal, your purchase register is in Tally. Today you do this in Excel with VLOOKUPs. Watch."

if [[ -f data/gstr2b.json ]]; then
    run $PYTHON main.py gstr2b-recon --import data/gstr2b.json
else
    echo "${YELLOW}  data/gstr2b.json missing - using sample file${RESET}"
    run $PYTHON main.py gstr2b-recon --import data/sample_gstr2b.json
fi

narrate "See the yellow bucket - supplier didn't file. That's the ITC you'll lose. How much was that for you last month? Listen carefully - if they say more than 50,000 rupees, they will pay for this tool."

section_timer "Section 3 done"
pause 3

# ============================================================================
# Section 4 - E-invoice generation with IRN + QR  (~60 sec)
# ============================================================================
banner "Section 4 / 5 - E-invoice generation (IRN + QR code)"
section_timer "Section 4 starting"
narrate "E-invoice - one click, IRN and QR code generated, written back to TallyPrime automatically. No portal login, no JSON upload."

run $PYTHON main.py generate-einvoice --voucher-type sales --limit 3

if [[ -d data/einvoices ]]; then
    echo "${DIM}  Opening the first PDF in your browser...${RESET}"
    latest_pdf=$(ls -t data/einvoices/*.pdf 2>/dev/null | head -1 || true)
    if [[ -n "${latest_pdf:-}" ]]; then
        echo "${GREEN}  Generated: ${latest_pdf}${RESET}"
        if [[ $DRY_RUN -eq 0 ]] && [[ $AUTO_MODE -eq 0 ]]; then
            xdg-open "$latest_pdf" >/dev/null 2>&1 || true
        fi
    fi
fi

narrate "Same flow works from the dashboard or via API. Three invoices, three IRNs, three QR codes - in under 15 seconds."

section_timer "Section 4 done"
pause 3

# ============================================================================
# Section 5 - WhatsApp bot query (AI wow moment)  (~60 sec)
# ============================================================================
banner "Section 5 / 5 - WhatsApp bot - natural language query"
section_timer "Section 5 starting"
narrate "Last 30 seconds - this is the wow moment. I'm going to ask the WhatsApp bot a question in plain English, no SQL, no formulas."

echo "${DIM}  Pretend to send WhatsApp message: 'show sales last month'${RESET}"
run $PYTHON -m ai.whatsapp_bot --query "show sales last month"

narrate "That's it - 5 minutes, from raw TallyPrime to ITC reconciliation to e-invoice to a WhatsApp bot that answers your owner's questions on a Sunday morning. What would you like to see next?"

section_timer "Section 5 done"
pause 3

# ============================================================================
# Wrap-up
# ============================================================================
banner "Demo complete"
TOTAL_ELAPSED=$(( $(date +%s) - START_TIME ))
echo "Total elapsed: ${TOTAL_ELAPSED}s  (target: 300s = 5 min)"
echo "Failed steps: ${FAIL_COUNT}"
echo ""
if [[ $FAIL_COUNT -gt 0 ]]; then
    echo "${YELLOW}One or more steps failed. Use the fallback recording at${RESET}"
    echo "${YELLOW}  data/demo_fallback.mp4${RESET}"
    echo "${YELLOW}to walk the prospect through the missing piece asynchronously.${RESET}"
    exit 2
fi
echo "${GREEN}All sections passed. Proceed to the closing script (Q15-Q20 in the playbook).${RESET}"
exit 0
