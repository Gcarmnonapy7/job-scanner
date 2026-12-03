#!/usr/bin/env python3
"""Single entry point for the job scanner.

Examples:
    python3 main.py --all
    python3 main.py search "fabric" --market europe
    python3 main.py collect --companies companies.txt
    python3 main.py linkedin --keyword "data engineer" --location "Brazil"
    python3 main.py health --file qualified_jobs.json
    python3 main.py auth --check
    python3 main.py apply --keyword "data engineer" --location "Brazil" --dry-run
    python3 main.py copilot --min-score 60
"""

import sys

from collect_jobs import main as collect_main
from search_jobs import main as search_main


def main():
    """Dispatch to collect, linkedin, search, health, auth, apply, or copilot commands."""
    if len(sys.argv) > 1 and sys.argv[1] == "collect":
        sys.argv.pop(1)
        collect_main()
        return

    if len(sys.argv) > 1 and sys.argv[1] == "linkedin":
        sys.argv.pop(1)
        from linkedin_scraper import main as linkedin_main
        linkedin_main()
        return

    if len(sys.argv) > 1 and sys.argv[1] in ("auth", "login"):
        sys.argv.pop(1)
        from linkedin_auth import main as auth_main
        auth_main()
        return

    if len(sys.argv) > 1 and sys.argv[1] in ("apply", "apply-linkedin"):
        sys.argv.pop(1)
        from linkedin_auto_apply import main as apply_main
        apply_main()
        return

    if len(sys.argv) > 1 and sys.argv[1] in ("copilot", "assisted"):
        sys.argv.pop(1)
        from linkedin_copilot import main as copilot_main
        copilot_main()
        return

    if len(sys.argv) > 1 and sys.argv[1] in ("health", "audit"):
        sys.argv.pop(1)
        from health_checker import main as health_main
        health_main()
        return

    if len(sys.argv) > 1 and sys.argv[1] == "search":
        sys.argv.pop(1)

    search_main()


if __name__ == "__main__":
    main()
