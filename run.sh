#!/usr/bin/env bash
# ==============================================================================
# vagas-scanner - Job Scanner & LinkedIn Apply Runner
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

PYTHON_BIN="python3"
if ! command -v "$PYTHON_BIN" &> /dev/null; then
    echo "[-] Error: python3 is not installed or not in PATH."
    exit 1
fi

print_header() {
    echo "=================================================================="
    echo "   VAGAS-SCANNER: DATA ENGINEER JOB SCANNER & LINKEDIN APPLY"
    echo "=================================================================="
}

show_menu() {
    print_header
    echo "Select an action to run:"
    echo "  [1] Search & Rank Jobs (Fabric, Azure, Python, SQL)"
    echo "  [2] Scrape LinkedIn Jobs (24h -> 3d -> 7d Health Rules)"
    echo "  [3] Collect ATS Jobs (from companies.txt)"
    echo "  [4] Automated LinkedIn Easy Apply (1 PT-BR + 1 EN / hour)"
    echo "  [5] LinkedIn Chrome Co-Pilot (Assisted Pre-fill & Save)"
    echo "  [6] Audit Job Health / Purge F-tier"
    echo "  [7] Configure LinkedIn Credentials (.env / Login Test)"
    echo "  [8] Run Test Suite"
    echo "  [0] Exit"
    echo ""
    read -rp "Enter choice [1-8, 0]: " choice
    echo ""

    case "$choice" in
        1)
            read -rp "Enter search keyword (press Enter for all): " query
            read -rp "Enter market/location (e.g. Brazil, Europe, remote) [default: all]: " market
            read -rp "Only jobs accepting Brazilian remote employees? (y/N): " br_ans
            cmd=("$PYTHON_BIN" main.py search)
            if [ -n "$query" ]; then cmd+=("$query"); else cmd+=(--all); fi
            if [ -n "$market" ]; then cmd+=(--location "$market"); fi
            if [[ "$br_ans" =~ ^[Yy]$ ]]; then cmd+=(--brazil-remote); fi
            "${cmd[@]}"
            ;;
        2)
            read -rp "Enter keyword [default: data engineer]: " kw
            kw="${kw:-data engineer}"
            read -rp "Enter location [default: Brazil]: " loc
            loc="${loc:-Brazil}"
            read -rp "Max jobs to collect [default: 15]: " limit
            limit="${limit:-15}"
            read -rp "Remote only? (y/N): " remote_ans
            remote_flag=()
            if [[ "$remote_ans" =~ ^[Yy]$ ]]; then remote_flag=(--remote); fi
            echo "[*] Scraping LinkedIn with health rules..."
            "$PYTHON_BIN" main.py linkedin --keyword "$kw" --location "$loc" --limit "$limit" "${remote_flag[@]}"
            ;;
        3)
            echo "[*] Collecting from public ATS for companies in companies.txt..."
            "$PYTHON_BIN" main.py collect --companies companies.txt
            ;;
        4)
            echo "[*] LinkedIn Easy Apply Automator (1 PT-BR + 1 EN per hour)"
            read -rp "Hourly cycles (1 cycle = 1 PT-BR + 1 EN) [default: 1]: " acycles
            acycles="${acycles:-1}"
            read -rp "Only jobs accepting Brazilian remote employees? (y/N): " abr_ans
            read -rp "Mode: [1] Dry-run (review without submit, recommended), [2] Live auto-submit: " amode
            apply_cmd=("$PYTHON_BIN" main.py apply --cycles "$acycles")
            if [[ "$abr_ans" =~ ^[Yy]$ ]]; then apply_cmd+=(--brazil-remote); fi
            if [ "$amode" = "2" ]; then apply_cmd+=(--auto); fi
            "${apply_cmd[@]}"
            ;;
        5)
            echo "[*] Starting LinkedIn Chrome Co-Pilot..."
            read -rp "Min Health Score (0-100) [default: 60]: " mscore
            mscore="${mscore:-60}"
            read -rp "Max jobs to inspect [default: 15]: " climit
            climit="${climit:-15}"
            "$PYTHON_BIN" main.py copilot --min-score "$mscore" --limit "$climit"
            ;;
        6)
            echo "[*] Auditing Job Health and Quality..."
            read -rp "File to inspect [default: qualified_jobs.json]: " hfile
            hfile="${hfile:-qualified_jobs.json}"
            read -rp "Action: [1] Audit report, [2] Purge F-tier jobs directly: " haction
            if [ "$haction" = "2" ]; then
                "$PYTHON_BIN" main.py health --file "$hfile" --purge-f
            else
                "$PYTHON_BIN" main.py health --file "$hfile"
            fi
            ;;
        7)
            echo "[*] LinkedIn Credentials Setup"
            read -rp "Action: [1] Save credentials (.env), [2] Check status, [3] Test browser login: " auth_action
            case "$auth_action" in
                2) "$PYTHON_BIN" main.py auth --check ;;
                3) "$PYTHON_BIN" main.py auth --test-login ;;
                *) "$PYTHON_BIN" main.py auth ;;
            esac
            ;;
        8)
            echo "[*] Running unit test suite..."
            "$PYTHON_BIN" -m unittest discover tests
            ;;
        0)
            echo "Exiting."
            exit 0
            ;;
        *)
            echo "[-] Invalid choice: $choice"
            exit 1
            ;;
    esac
}

# CLI Argument Dispatch
if [ $# -eq 0 ]; then
    show_menu
    exit 0
fi

case "$1" in
    search)
        shift
        "$PYTHON_BIN" main.py search "$@"
        ;;
    linkedin)
        shift
        "$PYTHON_BIN" main.py linkedin "$@"
        ;;
    collect)
        shift
        "$PYTHON_BIN" main.py collect "$@"
        ;;
    apply|apply-linkedin)
        shift
        "$PYTHON_BIN" main.py apply "$@"
        ;;
    copilot|assisted)
        shift
        "$PYTHON_BIN" main.py copilot "$@"
        ;;
    health|audit)
        shift
        "$PYTHON_BIN" main.py health "$@"
        ;;
    purge-f|clean)
        shift
        "$PYTHON_BIN" main.py health --file "${1:-qualified_jobs.json}" --purge-f "$@"
        ;;
    auth|login)
        shift
        "$PYTHON_BIN" main.py auth "$@"
        ;;
    test)
        shift
        "$PYTHON_BIN" -m unittest discover tests "$@"
        ;;
    help|--help|-h)
        print_header
        echo "Usage: ./run.sh [command] [options...]"
        echo ""
        echo "Commands:"
        echo "  (no args)             Open interactive menu"
        echo "  search [query]        Search & rank jobs in database"
        echo "  linkedin [options]    Scrape LinkedIn jobs (with health rules)"
        echo "  collect [options]     Collect jobs from ATS (from companies.txt)"
        echo "  apply [options]       Run LinkedIn Easy Apply automator"
        echo "  copilot [options]     Run LinkedIn Chrome Co-Pilot (Assisted Pre-fill & Save)"
        echo "  health [options]      Audit job health & quality (0-100 score)"
        echo "  clean [file]          Purge F-tier jobs from database"
        echo "  auth [options]        Save LinkedIn credentials (.env) & test login"
        echo "  test                  Run unittest test suite"
        echo ""
        echo "Examples:"
        echo "  ./run.sh auth"
        echo "  ./run.sh auth --test-login"
        echo "  ./run.sh search fabric --market europe"
        echo "  ./run.sh search 'data engineer' --brazil-remote"
        echo "  ./run.sh linkedin --keyword 'data engineer' --location 'Brazil'"
        echo "  ./run.sh collect --companies companies.txt"
        echo "  ./run.sh copilot --min-score 70"
        echo "  ./run.sh health --file qualified_jobs.json"
        echo "  ./run.sh apply --cycles 1 --dry-run"
        echo "  ./run.sh apply --cycles 3 --auto"
        ;;
    *)
        echo "[-] Unknown command: $1"
        echo "Run './run.sh help' for usage instructions."
        exit 1
        ;;
esac
