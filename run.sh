#!/usr/bin/env bash
# ==============================================================================
# vagas-scanner - Job Scanner & AI Resume Tailoring Runner
# ==============================================================================

set -e

# Resolve script directory and project root
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

PYTHON_BIN="python3"
if ! command -v "$PYTHON_BIN" &> /dev/null; then
    echo "[-] Error: python3 is not installed or not in PATH."
    exit 1
fi

print_header() {
    echo "=================================================================="
    echo "   🚀 VAGAS-SCANNER: DATA ENGINEER JOB FINDER & RESUME TAILOR    "
    echo "=================================================================="
}

show_menu() {
    print_header
    echo "Select an action to run:"
    echo "  [1] 🔍 Search & Rank Jobs (Fabric, Azure, Python, SQL)"
    echo "  [2] 🌐 Scrape LinkedIn Jobs (14-day Health Rules)"
    echo "  [3] 🏢 Collect ATS Jobs (from companies.txt)"
    echo "  [4] 🤖 Launch AI Resume Tailoring Session (interactive / latest)"
    echo "  [5] ⚡ Run Full Pipeline (LinkedIn Scrape -> Search -> AI Resume)"
    echo "  [6] 🧪 Run Test Suite"
    echo "  [0] ❌ Exit"
    echo ""
    read -rp "Enter choice [1-6, 0]: " choice
    echo ""

    case "$choice" in
        1)
            read -rp "Enter search keyword (press Enter for all): " query
            read -rp "Enter market/location (e.g. Brazil, Europe, remote) [default: all]: " market
            cmd=("$PYTHON_BIN" main.py search)
            if [ -n "$query" ]; then cmd+=("$query"); else cmd+=(--all); fi
            if [ -n "$market" ]; then cmd+=(--location "$market"); fi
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
            echo "[*] Launching AI Resume Tailoring Session..."
            "$PYTHON_BIN" main.py session
            ;;
        5)
            echo "[1/3] Scraping fresh LinkedIn jobs..."
            "$PYTHON_BIN" main.py linkedin --keyword "data engineer" --location "Brazil" --limit 10
            echo ""
            echo "[2/3] Searching and ranking top opportunities..."
            "$PYTHON_BIN" main.py search --all --max-results 5
            echo ""
            echo "[3/3] Generating tailored resume for the #1 ranked job..."
            "$PYTHON_BIN" main.py session --latest
            ;;
        6)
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
    session|tailor)
        shift
        "$PYTHON_BIN" main.py session "$@"
        ;;
    test)
        shift
        "$PYTHON_BIN" -m unittest discover tests "$@"
        ;;
    full|pipeline)
        echo "[1/3] Scraping fresh LinkedIn jobs..."
        "$PYTHON_BIN" main.py linkedin --keyword "data engineer" --location "Brazil" --limit 10
        echo ""
        echo "[2/3] Searching and ranking top opportunities..."
        "$PYTHON_BIN" main.py search --all --max-results 5
        echo ""
        echo "[3/3] Generating tailored resume for the #1 ranked job..."
        "$PYTHON_BIN" main.py session --latest
        ;;
    help|--help|-h)
        print_header
        echo "Usage: ./run.sh [command] [options...]"
        echo ""
        echo "Commands:"
        echo "  (no args)             Open interactive menu"
        echo "  search [query]        Search & rank jobs in database"
        echo "  linkedin [options]    Scrape LinkedIn jobs (with health rules)"
        echo "  collect [options]     Collect jobs from ATS"
        echo "  session [options]     Run AI resume tailoring session"
        echo "  full                  Run full pipeline (Scrape -> Rank -> Tailor)"
        echo "  test                  Run unittest test suite"
        echo ""
        echo "Examples:"
        echo "  ./run.sh search fabric --market europe"
        echo "  ./run.sh linkedin --keyword 'data engineer' --location 'Brazil' --limit 20"
        echo "  ./run.sh session --latest"
        echo "  ./run.sh session --url 'https://br.linkedin.com/jobs/view/4429540976'"
        echo "  ./run.sh full"
        ;;
    *)
        # Forward directly to main.py
        "$PYTHON_BIN" main.py "$@"
        ;;
esac

