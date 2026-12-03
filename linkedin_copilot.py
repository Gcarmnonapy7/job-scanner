#!/usr/bin/env python3
"""LinkedIn Chrome Co-Pilot & Assisted Apply Runner.

Provides an interactive assistant that runs in a visible Chrome window:
1. Connects via persistent user session (.linkedin_session/) so your credentials stay safe locally.
2. Navigates to verified, healthy job opportunities.
3. Lets you save opportunities directly to your LinkedIn account ('Saved Jobs') with one click.
4. Pre-fills Easy Apply applications using profile.json and form_answers.py, but PAUSES
   at the final review screen so YOU make the final check and submit yourself.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import random
import re
import sys
import time
import webbrowser
from typing import Any, Dict, List, Optional

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

from form_answers import FormAnswerer
from health_checker import assess_job_health
from linkedin_auth import ensure_linkedin_login
from linkedin_auto_apply import (
    DEFAULT_RESUME_EN,
    DEFAULT_RESUME_PT,
    detect_job_language,
)
from search_jobs import FRESHNESS_WINDOWS_DAYS, format_freshness_window
try:
    from remote_filter import is_brazil_remote_eligible
except ImportError:
    from search_jobs import is_brazil_remote_eligible

SESSION_DIR = os.path.join(AQUI, ".linkedin_session")
COPILOT_HISTORY = os.path.join(AQUI, "copilot_history.json")
DEFAULT_RESUME = DEFAULT_RESUME_EN


def load_copilot_history(path: str = COPILOT_HISTORY) -> Dict[str, Any]:
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    return {"saved": [], "prefilled": [], "skipped": []}


def record_copilot_action(action: str, job: Dict[str, Any], path: str = COPILOT_HISTORY):
    history = load_copilot_history(path)
    entry = {
        "id": job.get("id") or job.get("url"),
        "title": job.get("title"),
        "company": job.get("company"),
        "url": job.get("url"),
        "timestamp": datetime.datetime.now().isoformat(),
    }
    action_key = action.lower()
    if action_key not in history:
        history[action_key] = []

    # Prevent duplicate records for the same job under the same action
    if not any(item.get("id") == entry["id"] for item in history[action_key]):
        history[action_key].append(entry)

    with open(path, "w", encoding="utf-8") as fh:
        json.dump(history, fh, ensure_ascii=False, indent=2)


def human_sleep(min_sec: float = 1.0, max_sec: float = 2.5):
    time.sleep(random.uniform(min_sec, max_sec))


class LinkedInCopilot:
    """Interactive Chrome assistant for LinkedIn job browsing and assisted applications."""

    def __init__(
        self,
        resume_path: Optional[str] = None,
        user_data_dir: str = SESSION_DIR,
        profile_path: Optional[str] = None,
        resume_pt: str = DEFAULT_RESUME_PT,
        resume_en: str = DEFAULT_RESUME_EN,
    ):
        self.resume_path = resume_path if (resume_path and os.path.exists(resume_path)) else None
        self.resume_pt = resume_pt
        self.resume_en = resume_en
        self.user_data_dir = user_data_dir
        self.answerer = FormAnswerer(profile_path=profile_path)
        os.makedirs(self.user_data_dir, exist_ok=True)

    def resolve_resume(self, job: Dict[str, Any]) -> str:
        """Pick PT-BR or EN PDF resume from job text unless an explicit override was set."""
        if self.resume_path:
            return self.resume_path
        lang = detect_job_language(
            job.get("title", ""),
            job.get("description") or job.get("body", ""),
            job.get("location", ""),
        )
        return self.resume_pt if lang == "pt" else self.resume_en

    def launch_browser_context(self, playwright):
        """Launch a persistent Chrome context with saved cookies and session state."""
        args = [
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--start-maximized",
        ]
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=self.user_data_dir,
            headless=False,
            viewport=None,  # Use maximized window size
            args=args,
            slow_mo=80,
        )
        return context

    def check_login_status(self, page) -> bool:
        """Check whether the user is logged into LinkedIn."""
        try:
            page.goto("https://www.linkedin.com/feed/", timeout=15000)
            human_sleep(1.5, 2.5)
            # Logged in signs: nav bar, identity icon, global search input
            nav = page.locator("nav.global-nav, button.global-nav__primary-link-me-menu-trigger, input.search-global-typeahead__input")
            return nav.count() > 0
        except Exception:
            return False

    def prompt_login_if_needed(self, page):
        """Ensure the LinkedIn browser session is authenticated via session or .env."""
        ensure_linkedin_login(page, headless=False)

    def save_job_to_account(self, page) -> bool:
        """Click the native LinkedIn 'Save' button to store the job in the user's account."""
        try:
            # Selectors for LinkedIn's save button
            save_selectors = [
                "button.jobs-save-button",
                "button[aria-label*='Save job']",
                "button[aria-label*='Salvar vaga']",
                "button[aria-label*='Save']",
                "button[aria-label*='Salvar']",
            ]

            save_btn = None
            for sel in save_selectors:
                candidate = page.locator(sel).first
                if candidate.count() > 0 and candidate.is_visible():
                    save_btn = candidate
                    break

            if not save_btn:
                print("     [-] Could not locate Save button on this page.")
                return False

            btn_text = (save_btn.inner_text() or "").strip().lower()
            btn_aria = (save_btn.get_attribute("aria-label") or "").strip().lower()

            if "unsave" in btn_text or "unsave" in btn_aria or "remover" in btn_text or "remover" in btn_aria:
                print("     [i] Job is ALREADY saved in your LinkedIn account.")
                return True

            save_btn.click()
            human_sleep(1.0, 2.0)
            print("     [OK] Job successfully saved to your LinkedIn account! (Check 'My Jobs' -> 'Saved Jobs')")
            return True

        except Exception as e:
            print(f"     [-] Failed to save job: {e}")
            return False

    def assisted_prefill(self, page, job: Dict[str, Any]) -> bool:
        """Click Easy Apply, pre-fill all known fields, and pause at the review step."""
        title = job.get("title", "Role")
        company = job.get("company", "Company")

        # 1. Locate Easy Apply button
        apply_selectors = [
            "button.jobs-apply-button",
            "button[aria-label*='Easy Apply']",
            "button[aria-label*='Candidatura simplificada']",
            "button:has-text('Easy Apply')",
            "button:has-text('Candidatura simplificada')",
        ]

        apply_btn = None
        for sel in apply_selectors:
            candidate = page.locator(sel).first
            if candidate.count() > 0 and candidate.is_visible():
                apply_btn = candidate
                break

        if not apply_btn:
            print("     [-] No Easy Apply button found (might be an external redirect job).")
            return False

        print(f"     [*] Clicking Easy Apply for {title} @ {company}...")
        apply_btn.click()
        human_sleep(1.5, 2.5)

        modal = page.locator("div[role='dialog'], div.jobs-easy-apply-modal").first
        if modal.count() == 0:
            print("     [-] Easy Apply modal did not appear.")
            return False

        active_resume = self.resolve_resume(job)
        max_steps = 8
        step = 0
        while step < max_steps:
            step += 1
            human_sleep(1.0, 2.0)

            # Fill text inputs
            self._fill_text_inputs(modal)

            # Fill select & radios
            self._fill_select_and_radios(modal)

            # Upload resume if requested
            self._handle_resume_upload(modal, resume_path=active_resume)

            # Check if we have reached the review / submit screen
            submit_btn = modal.locator(
                "button[aria-label*='Submit application'], button:has-text('Submit application'), button:has-text('Enviar candidatura')"
            ).first

            if submit_btn.count() > 0 and submit_btn.is_visible():
                print("\n" + "=" * 65)
                print(f"  [*] CO-PILOT: FORM PRE-FILLED FOR {title.upper()}")
                print("=" * 65)
                print("The form is fully pre-filled in your open Chrome browser window!")
                print("Take your time to:")
                print("  1. Review your contact info and answers.")
                print("  2. Check the uploaded resume.")
                print("  3. Click 'Submit application' yourself in Chrome when ready.")
                print("=" * 65 + "\n")
                return True

            # Proceed to next step
            next_btn = modal.locator(
                "button[aria-label*='Continue to next step'], button[aria-label*='Review your application'], button:has-text('Next'), button:has-text('Avançar'), button:has-text('Review'), button:has-text('Revisar')"
            ).first

            if next_btn.count() > 0 and next_btn.is_visible():
                next_btn.click()
                continue
            else:
                # May have encountered required fields that need manual attention
                print("     [i] Modal waiting for manual input on current screen.")
                return True

        return True

    def _fill_text_inputs(self, modal):
        """Fill text and numeric input elements inside modal."""
        inputs = modal.locator("input[type='text'], input[type='tel'], input[type='email'], input:not([type])").all()
        for inp in inputs:
            try:
                if not inp.is_visible():
                    continue
                current_val = inp.input_value().strip()
                label = self._extract_input_label(inp)
                if not label:
                    continue

                if not current_val:
                    ans_num = self.answerer.answer_numeric(label)
                    if ans_num is not None:
                        inp.fill(str(ans_num))
                        human_sleep(0.3, 0.7)
                        continue
                    ans = self.answerer.answer_text(label)
                    if ans:
                        inp.fill(ans)
                        human_sleep(0.3, 0.7)
            except Exception:
                pass

        # Handle numeric inputs
        num_inputs = modal.locator("input[type='number']").all()
        for inp in num_inputs:
            try:
                if not inp.is_visible():
                    continue
                current_val = inp.input_value().strip()
                label = self._extract_input_label(inp)
                if not label:
                    continue

                if not current_val:
                    years = self.answerer.answer_numeric(label)
                    if years is not None:
                        inp.fill(str(years))
                        human_sleep(0.3, 0.6)
            except Exception:
                pass

    def _fill_select_and_radios(self, modal):
        """Fill dropdown selects and yes/no radio groups."""
        # Radio groups
        fieldsets = modal.locator("fieldset").all()
        for fs in fieldsets:
            try:
                legend = fs.locator("legend").first
                legend_text = legend.inner_text().strip() if legend.count() > 0 else ""
                if not legend_text:
                    continue

                labels = [lbl.inner_text().strip() for lbl in fs.locator("label").all()]
                choice = self.answerer.answer_radio(legend_text, labels)
                if choice:
                    target_radio = fs.locator(f"label:has-text('{choice}')").first
                    if target_radio.count() > 0:
                        target_radio.click()
                        human_sleep(0.2, 0.5)
            except Exception:
                pass

        # Select dropdowns
        selects = modal.locator("select").all()
        for sel in selects:
            try:
                if not sel.is_visible():
                    continue
                label = self._extract_input_label(sel)
                if not label:
                    continue

                options = sel.locator("option").all()
                opt_texts = [o.inner_text().strip() for o in options if o.get_attribute("value")]
                choice = self.answerer.answer_radio(label, opt_texts)
                if choice:
                    sel.select_option(label=choice)
                    human_sleep(0.3, 0.6)
            except Exception:
                pass

    def _handle_resume_upload(self, modal, resume_path: Optional[str] = None):
        """Attach the resolved PT-BR or EN resume PDF if an upload input is present."""
        target_resume = resume_path or self.resume_path
        if not target_resume or not os.path.exists(target_resume):
            return
        try:
            file_input = modal.locator("input[type='file'][name*='resume'], input[type='file']").first
            if file_input.count() > 0:
                file_input.set_input_files(target_resume)
                print(f"     [*] Attached resume: {os.path.basename(target_resume)}")
                human_sleep(1.0, 1.8)
        except Exception:
            pass

    def _extract_input_label(self, element) -> str:
        """Extract the human-readable question or label for an input."""
        try:
            input_id = element.get_attribute("id")
            if input_id:
                label_el = element.page.locator(f"label[for='{input_id}']").first
                if label_el.count() > 0:
                    return label_el.inner_text().strip()

            parent_label = element.locator("xpath=ancestor::label").first
            if parent_label.count() > 0:
                return parent_label.inner_text().strip()

            aria_label = element.get_attribute("aria-label")
            if aria_label:
                return aria_label.strip()
        except Exception:
            pass
        return ""

    def run_interactive_session(self, jobs: List[Dict[str, Any]]):
        """Run the interactive Co-Pilot console loop in Chrome."""
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            context = self.launch_browser_context(playwright)
            page = context.new_page()

            self.prompt_login_if_needed(page)

            print("\n" + "=" * 65)
            print("  [*] CHROME CO-PILOT ACTIVATED")
            print(f"  Target Queue: {len(jobs)} verified opportunities")
            print("=" * 65)
            print("Controls for each job:")
            print("  [Enter] / [A] -> Pre-fill Easy Apply form with AI (leaves review to you)")
            print("  [S]           -> Save job directly to your LinkedIn account ('Saved Jobs')")
            print("  [O]           -> Open job in your default system browser")
            print("  [K]           -> Skip to next job")
            print("  [Q]           -> Quit Co-Pilot")
            print("=" * 65 + "\n")

            total_saved = 0
            total_prefilled = 0

            for idx, job in enumerate(jobs, 1):
                url = job.get("url") or ""
                title = job.get("title", "Untitled Role")
                company = job.get("company", "Company")
                location = job.get("location", "Location")

                report = assess_job_health(job)

                print("-" * 65)
                print(f"[{idx}/{len(jobs)}] {title} @ {company}")
                print(f"     Location: {location} | Health Score: [{report.grade} | {report.score}/100]")
                if report.highlights:
                    print(f"     Highlights: {', '.join(report.highlights[:2])}")
                if report.warnings:
                    print(f"     Warnings: {', '.join(report.warnings[:2])}")
                print(f"     URL: {url}")
                print("-" * 65)

                if url:
                    try:
                        page.goto(url, timeout=20000)
                        human_sleep(1.5, 2.5)
                    except Exception as e:
                        print(f"     [-] Could not load page: {e}")

                while True:
                    choice = input("\nAction [Enter=Pre-fill, S=Save, O=Open in Browser, K=Skip, Q=Quit]: ").strip().lower()

                    if choice == "q":
                        print("\n[+] Exiting Co-Pilot session. Have a productive day!")
                        context.close()
                        return

                    elif choice == "s":
                        if self.save_job_to_account(page):
                            total_saved += 1
                            record_copilot_action("saved", job)
                        break

                    elif choice in ["", "a"]:
                        print(f"[*] Starting AI Assisted Pre-fill in Chrome...")
                        success = self.assisted_prefill(page, job)
                        if success:
                            total_prefilled += 1
                            record_copilot_action("prefilled", job)
                            input("Press [Enter] in this terminal when you have finished reviewing/submitting in Chrome...")
                        break

                    elif choice == "o":
                        print(f"[*] Opening in system browser: {url}")
                        webbrowser.open(url)

                    elif choice == "k":
                        print("     [-] Skipped.")
                        record_copilot_action("skipped", job)
                        break

                    else:
                        print("     [?] Unrecognized command. Please press Enter, S, O, K, or Q.")

            print("\n" + "=" * 65)
            print("  [OK] CO-PILOT SESSION COMPLETED")
            print(f"  Jobs Saved to Account: {total_saved}")
            print(f"  Jobs Assisted & Pre-filled: {total_prefilled}")
            print("=" * 65 + "\n")
            context.close()


def load_target_jobs(
    file_path: str = "qualified_jobs.json",
    min_health_score: int = 60,
    limit: int = 15,
    brazil_remote: bool = False,
    max_age_days: Optional[int] = None,
    today: Optional[datetime.date] = None,
) -> List[Dict[str, Any]]:
    """Load and prioritize healthy opportunities for Co-Pilot (24h -> 3d -> 7d fallback)."""
    target_path = os.path.join(AQUI, file_path) if not os.path.isabs(file_path) else file_path
    if not os.path.exists(target_path):
        return []

    with open(target_path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)

    items = raw if isinstance(raw, list) else (raw.get("jobs") or list(raw.values()))
    windows = (max_age_days,) if max_age_days is not None else FRESHNESS_WINDOWS_DAYS

    for window_days in windows:
        valid_jobs = []
        for item in items:
            if not isinstance(item, dict):
                continue
            if brazil_remote:
                eligible, _ = is_brazil_remote_eligible(item)
                if not eligible:
                    continue

            report = assess_job_health(item, max_age_days=window_days, today=today)
            if report.score >= min_health_score:
                item_copy = dict(item)
                item_copy["health_score"] = report.score
                item_copy["health_grade"] = report.grade
                item_copy["brazil_remote"] = report.is_brazil_remote
                item_copy["brazil_remote_reason"] = report.brazil_remote_reason
                item_copy["freshness_window_days"] = window_days
                valid_jobs.append(item_copy)

        if valid_jobs:
            # Sort by health score descending
            valid_jobs.sort(key=lambda x: x.get("health_score", 0), reverse=True)
            return valid_jobs[:limit]

    return []


def main():
    parser = argparse.ArgumentParser(description="LinkedIn Chrome Co-Pilot and Assisted Apply.")
    parser.add_argument("--file", default="qualified_jobs.json", help="Source JSON database file")
    parser.add_argument("--min-score", type=int, default=60, help="Minimum health score (default: 60)")
    parser.add_argument("--limit", type=int, default=15, help="Number of opportunities to process (default: 15)")
    parser.add_argument("--max-age-days", type=int, default=None,
                        help="Override freshness window in days (default: progressive 24h -> 3d -> 7d)")
    parser.add_argument("--brazil-remote", "--remote-brazil", "--brazil-only", action="store_true",
                        help="Filter for jobs that accept Brazilian remote employees")
    parser.add_argument("--url", help="Direct LinkedIn job URL to open and co-pilot")
    parser.add_argument("--save-only", action="store_true", help="Automatically save all loaded jobs to account")
    parser.add_argument("--resume", default=None, help="Optional explicit PDF override (default: auto-selects PT-BR or EN PDF from resumes/)")

    args = parser.parse_args()

    copilot = LinkedInCopilot(resume_path=args.resume)

    if args.url:
        jobs = [{"id": args.url, "url": args.url, "title": "Target Opportunity", "company": "LinkedIn Job"}]
        window_note = ""
    else:
        jobs = load_target_jobs(
            file_path=args.file,
            min_health_score=args.min_score,
            limit=args.limit,
            brazil_remote=args.brazil_remote,
            max_age_days=args.max_age_days,
        )
        if not jobs:
            filter_msg = " (filtered for Brazilian remote employees)" if args.brazil_remote else ""
            print(f"[-] No jobs with health score >= {args.min_score}{filter_msg} found in {args.file}.")
            print("    Try scraping fresh LinkedIn jobs first: python3 main.py linkedin --keyword 'data engineer'")
            sys.exit(1)
        window_note = f" [Window: {format_freshness_window(jobs[0]['freshness_window_days'])}]"

    filter_desc = " [Filter: Brazilian Remote Eligible]" if args.brazil_remote else ""
    print(f"[*] Starting LinkedIn Chrome Co-Pilot with {len(jobs)} candidates{filter_desc}{window_note}.")
    copilot.run_interactive_session(jobs)


if __name__ == "__main__":
    main()
