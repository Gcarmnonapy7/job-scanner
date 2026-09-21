#!/usr/bin/env python3
"""Single entry point for the job scanner.

Examples:
    python3 main.py --all
    python3 main.py search "fabric" --market europe
    python3 main.py collect --companies companies.txt
"""

import sys

from collect_jobs import main as collect_main
from search_jobs import main as search_main


def main():
    """Dispatch to the search, collection, linkedin scraper, or AI session command."""
    if len(sys.argv) > 1 and sys.argv[1] == "collect":
        sys.argv.pop(1)
        collect_main()
        return

    if len(sys.argv) > 1 and sys.argv[1] == "linkedin":
        sys.argv.pop(1)
        from linkedin_scraper import main as linkedin_main
        linkedin_main()
        return

    if len(sys.argv) > 1 and sys.argv[1] in ("session", "tailor"):
        sys.argv.pop(1)
        from ai_session import main as session_main
        session_main()
        return

    if len(sys.argv) > 1 and sys.argv[1] == "search":
        sys.argv.pop(1)

    search_main()


if __name__ == "__main__":
    main()
