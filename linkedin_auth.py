#!/usr/bin/env python3
"""Safe, local-only LinkedIn credential and session helper.

Stores credentials in a gitignored `.env` file with `0o600` permissions (never in
tracked source code) and reuses Playwright's persistent `.linkedin_session/`
directory. If LinkedIn presents a 2FA/security checkpoint, pauses cleanly for
manual completion in Chrome without attempting to bypass verification.

Usage:
    python3 linkedin_auth.py             # Save email & hidden password to .env
    python3 linkedin_auth.py --check     # Show credential & session status (masked)
    python3 linkedin_auth.py --test-login # Verify sign-in in visible Chrome window
    python3 linkedin_auth.py --clear     # Remove LinkedIn credentials from .env
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import time
from typing import Dict, List, Optional, Tuple

AQUI = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(AQUI, ".env")
ROOT_ENV_FILE = os.path.join(os.path.dirname(AQUI), ".env")
SESSION_DIR = os.path.join(AQUI, ".linkedin_session")

_LOGIN_BLOCK_TOKENS = ("login", "checkpoint", "challenge", "authwall")
_LOGGED_IN_URL_TOKENS = ("feed", "jobs", "mynetwork")
_NAV_SELECTOR = (
    "nav.global-nav, "
    "button.global-nav__primary-link-me-menu-trigger, "
    "input.search-global-typeahead__input"
)


def mask_email(email: str) -> str:
    """Return a masked email suitable for terminal display (e.g. g***@gmail.com)."""
    cleaned = (email or "").strip()
    if not cleaned:
        return ""
    if "@" not in cleaned:
        return f"{cleaned[0]}***"
    local, domain = cleaned.split("@", 1)
    prefix = local[0] if local else ""
    return f"{prefix}***@{domain}"


def _unescape_double_quoted(raw: str) -> str:
    out: List[str] = []
    i = 0
    while i < len(raw):
        if raw[i] == "\\" and i + 1 < len(raw) and raw[i + 1] in ('"', "\\"):
            out.append(raw[i + 1])
            i += 2
        else:
            out.append(raw[i])
            i += 1
    return "".join(out)


def parse_env_file(path: str) -> Dict[str, str]:
    """Parse key=value pairs from a local .env file."""
    if not path or not os.path.exists(path):
        return {}
    values: Dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, val = stripped.split("=", 1)
            key = key.strip()
            if not key:
                continue
            val = val.strip()
            if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
                val = _unescape_double_quoted(val[1:-1])
            elif len(val) >= 2 and val[0] == "'" and val[-1] == "'":
                val = val[1:-1]
            values[key] = val
    return values


def load_linkedin_credentials(env_path: Optional[str] = None) -> Tuple[str, str]:
    """Load (email, password) from env vars first, then local .env files."""
    env_email = os.environ.get("LINKEDIN_EMAIL", "").strip()
    env_password = os.environ.get("LINKEDIN_PASSWORD", "")

    candidate_paths = [env_path] if env_path else [ENV_FILE, ROOT_ENV_FILE]
    file_email = ""
    file_password = ""
    for candidate in candidate_paths:
        parsed = parse_env_file(candidate)
        if not file_email and parsed.get("LINKEDIN_EMAIL"):
            file_email = parsed["LINKEDIN_EMAIL"].strip()
        if not file_password and parsed.get("LINKEDIN_PASSWORD"):
            file_password = parsed["LINKEDIN_PASSWORD"]

    email = env_email or file_email
    password = env_password or file_password
    return email, password


def _escape_double_quoted(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"')


def save_linkedin_credentials(email: str, password: str, path: str = ENV_FILE) -> str:
    """Save LinkedIn credentials to a local .env file with 0o600 permissions."""
    preserved_lines: List[str] = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if stripped.startswith("LINKEDIN_EMAIL=") or stripped.startswith("LINKEDIN_PASSWORD="):
                    continue
                preserved_lines.append(line.rstrip("\n"))

    # Remove trailing blank lines before appending LinkedIn keys
    while preserved_lines and not preserved_lines[-1].strip():
        preserved_lines.pop()

    preserved_lines.append(f'LINKEDIN_EMAIL="{_escape_double_quoted(email.strip())}"')
    preserved_lines.append(f'LINKEDIN_PASSWORD="{_escape_double_quoted(password)}"')

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(preserved_lines) + "\n")

    os.chmod(path, 0o600)
    return path


def clear_linkedin_credentials(path: str = ENV_FILE) -> bool:
    """Remove LINKEDIN_EMAIL and LINKEDIN_PASSWORD entries from .env."""
    if not os.path.exists(path):
        return False

    kept_lines: List[str] = []
    removed = False
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped.startswith("LINKEDIN_EMAIL=") or stripped.startswith("LINKEDIN_PASSWORD="):
                removed = True
                continue
            kept_lines.append(line.rstrip("\n"))

    if not removed:
        return False

    has_content = any(line.strip() for line in kept_lines)
    if not has_content:
        os.remove(path)
    else:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(kept_lines) + "\n")
        os.chmod(path, 0o600)
    return True


def _is_logged_in_url(url: str) -> bool:
    low = (url or "").lower()
    if any(token in low for token in _LOGIN_BLOCK_TOKENS):
        return False
    return any(token in low for token in _LOGGED_IN_URL_TOKENS)


def is_logged_in(page) -> bool:
    """Determine whether the Playwright page currently has an active LinkedIn session."""
    url_lower = str(getattr(page, "url", "") or "").lower()
    if any(token in url_lower for token in _LOGIN_BLOCK_TOKENS):
        return False
    if any(token in url_lower for token in _LOGGED_IN_URL_TOKENS):
        return True
    try:
        return page.locator(_NAV_SELECTOR).count() > 0
    except Exception:
        return False


def ensure_linkedin_login(
    page,
    env_path: Optional[str] = None,
    headless: bool = False,
    wait_timeout_ms: int = 180000,
) -> bool:
    """Ensure the browser page is authenticated on LinkedIn.

    1. Reuses active session cookies if already signed in.
    2. Otherwise signs in via saved local .env / env credentials if available.
    3. If a 2FA/checkpoint is shown or no credentials exist, lets the user complete
       verification in visible Chrome (or returns False in headless mode).
    """
    try:
        page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
    except Exception:
        page.goto("https://www.linkedin.com/feed/")
    time.sleep(2)

    if is_logged_in(page):
        print("[OK] Active LinkedIn session confirmed.")
        return True

    email, password = load_linkedin_credentials(env_path=env_path)
    if email and password:
        print(f"[*] Signing into LinkedIn with saved credentials ({mask_email(email)})...")
        try:
            page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
        except Exception:
            page.goto("https://www.linkedin.com/login")
        time.sleep(1.5)

        try:
            page.locator("#username").fill(email)
            page.locator("#password").fill(password)
            page.locator("button[type='submit']").click()
        except Exception as exc:
            print(f"[-] Could not submit LinkedIn login form: {exc}")
            return False

        try:
            page.wait_for_load_state("domcontentloaded")
        except Exception:
            pass
        time.sleep(3)

        if is_logged_in(page):
            print("[OK] Logged into LinkedIn! Session saved in .linkedin_session/.")
            return True

        url_lower = str(getattr(page, "url", "") or "").lower()
        if "checkpoint" in url_lower or "challenge" in url_lower:
            if headless:
                print(
                    "[-] LinkedIn requested 2FA / security verification. "
                    "Run once without --headless (e.g. './run.sh auth --test-login') "
                    "to complete verification in Chrome."
                )
                return False
            print(
                "[!] LinkedIn requested 2FA / security verification in Chrome. "
                "Please complete it manually in the browser window..."
            )
            page.wait_for_url(_is_logged_in_url, timeout=wait_timeout_ms)
            print("[OK] Verification completed! Session saved in .linkedin_session/.")
            return True

        print(
            "[-] LinkedIn sign-in did not complete. "
            "Verify LINKEDIN_EMAIL and LINKEDIN_PASSWORD in .env (or run './run.sh auth')."
        )
        return False

    if headless:
        print("[-] No active LinkedIn session and no credentials in .env. Run './run.sh auth' first.")
        return False

    print("\n" + "=" * 65)
    print("  [!] LINKEDIN LOGIN REQUIRED")
    print("=" * 65)
    print("No saved credentials found in .env.")
    print("Please log in directly inside the open Chrome browser window")
    print("(or run './run.sh auth' beforehand to store them locally).")
    print("Waiting for login to complete (session saves in .linkedin_session/)...")
    print("=" * 65 + "\n")

    try:
        page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
    except Exception:
        page.goto("https://www.linkedin.com/login")
    page.wait_for_url(_is_logged_in_url, timeout=wait_timeout_ms)
    print("[OK] Successfully logged in! Session preserved.")
    time.sleep(2)
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Configure local LinkedIn credentials (.env) and test browser session login."
    )
    parser.add_argument("--check", action="store_true", help="Show credential and session status without testing browser")
    parser.add_argument("--test-login", action="store_true", help="Launch visible Chrome and test LinkedIn sign-in")
    parser.add_argument("--clear", action="store_true", help="Remove saved LinkedIn credentials from .env")
    args = parser.parse_args()

    if args.clear:
        if clear_linkedin_credentials(ENV_FILE):
            print(f"[OK] Removed LinkedIn credentials from {ENV_FILE}")
        else:
            print(f"[i] No LinkedIn credentials found in {ENV_FILE}")
        return

    if args.check:
        email, password = load_linkedin_credentials()
        env_source = ENV_FILE if os.path.exists(ENV_FILE) else (ROOT_ENV_FILE if os.path.exists(ROOT_ENV_FILE) else "not created")
        session_exists = os.path.isdir(SESSION_DIR) and bool(os.listdir(SESSION_DIR))
        print("==================================================================")
        print("              LINKEDIN AUTHENTICATION STATUS                      ")
        print("==================================================================")
        print(f"Email (.env/env): {mask_email(email) if email else '[NOT SET]'}")
        print(f"Password:         {'[SET]' if password else '[NOT SET]'}")
        print(f"Env file:         {env_source}")
        print(f"Session dir:      {SESSION_DIR} ({'present' if session_exists else 'empty'})")
        print("==================================================================")
        return

    if args.test_login:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("[-] Error: Playwright is not installed. Run: python3 -m pip install playwright", file=sys.stderr)
            sys.exit(1)

        os.makedirs(SESSION_DIR, exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch_persistent_context(
                user_data_dir=SESSION_DIR,
                headless=False,
                args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
                viewport={"width": 1280, "height": 800},
            )
            page = browser.new_page()
            ok = ensure_linkedin_login(page, headless=False)
            browser.close()
            if not ok:
                sys.exit(1)
        return

    print("==================================================================")
    print("          CONFIGURE LOCAL LINKEDIN CREDENTIALS (.env)             ")
    print("==================================================================")
    print(f"Credentials are saved locally in: {ENV_FILE}")
    print("They are NEVER sent to git or stored in code (chmod 600 + gitignored).")
    print("")

    try:
        email = input("LinkedIn Email: ").strip()
        password = getpass.getpass("LinkedIn Password (hidden): ")
    except (EOFError, KeyboardInterrupt):
        print("\n[-] Cancelled.")
        sys.exit(1)

    if not email or not password:
        print("[-] Both email and password are required.")
        sys.exit(1)

    saved_path = save_linkedin_credentials(email, password, path=ENV_FILE)
    print(f"\n[OK] Credentials saved locally to {saved_path} (chmod 600, gitignored).")
    print("[*] Verify browser sign-in now with: ./run.sh auth --test-login")


if __name__ == "__main__":
    main()
