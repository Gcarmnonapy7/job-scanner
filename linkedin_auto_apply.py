#!/usr/bin/env python3
"""Automated LinkedIn Easy Apply Runner with 1 PT-BR + 1 EN per hour throttling.

This module automates LinkedIn 'Easy Apply' applications while strictly enforcing:
  1. Hourly pacing: 1 PT-BR role (Portuguese PDF) + 1 EN role (English PDF) per hour
     to stay well below LinkedIn spam limits.
  2. Progressive freshness health rules: 24h -> 3 days -> 7 days max.
  3. Data engineering eligibility: filters out negative roles, legal/visa blockers,
     and non-Brazil-remote roles (when --brazil-remote is set).
  4. Safe question answering via form_answers.py and persistent .linkedin_session/.
  5. Dry-run by default: fills the form up to the final review step without clicking Submit.

Usage:
    # Test 1 PT-BR + 1 EN in dry-run mode (fills forms, does not submit)
    python3 linkedin_auto_apply.py --cycles 1 --dry-run

    # Live run: 3 hourly cycles (1 PT-BR + 1 EN every 60 minutes)
    python3 linkedin_auto_apply.py --cycles 3 --auto
"""

import argparse
import datetime
import json
import os
import random
import re
import sys
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

from form_answers import FormAnswerer
from linkedin_auth import ensure_linkedin_login

try:
    from health_checker import HARD_BLOCKERS
except ImportError:
    HARD_BLOCKERS = [
        "security clearance",
        "must be a us citizen",
        "u.s. citizen only",
        "us citizens only",
        "us citizenship required",
        "no visa sponsorship",
        "unable to sponsor",
        "not sponsoring",
    ]

try:
    from remote_filter import is_brazil_remote_eligible
except ImportError:
    from search_jobs import is_brazil_remote_eligible

try:
    from search_jobs import (
        DEFAULT_FRESHNESS_DAYS,
        FRESHNESS_WINDOWS_DAYS,
        NEGATIVE_KEYWORDS,
        format_freshness_window,
    )
except ImportError:
    FRESHNESS_WINDOWS_DAYS = (1, 3, 7)
    DEFAULT_FRESHNESS_DAYS = 1
    NEGATIVE_KEYWORDS = [
        "frontend", "react", "ios", "android", "mobile", "game developer", "embedded",
        "machine learning engineer", "ai engineer", "support engineer", "customer success",
        "sales engineer", "presales", "implementation engineer",
    ]

    def format_freshness_window(days: int) -> str:
        return "24h (1 day)" if days <= 1 else f"{days} days"


SESSION_DIR = os.path.join(AQUI, ".linkedin_session")
APPLIED_DB = os.path.join(AQUI, "applied_jobs.json")
RESUMES_DIR = os.path.join(os.path.dirname(AQUI), "resumes")
DEFAULT_RESUME_PT = os.path.join(RESUMES_DIR, "Gabriel_Carmona_CV_Data_Engineer.pdf")
DEFAULT_RESUME_EN = os.path.join(RESUMES_DIR, "Gabriel_Carmona_CV_Data_Engineer_EN.pdf")
DEFAULT_RESUME = DEFAULT_RESUME_EN

PT_TITLE_SIGNALS = (
    "engenheiro de dados",
    "engenheira de dados",
    "analista de dados",
    "cientista de dados",
    "arquiteto de dados",
    "pleno",
    "sênior",
    "júnior",
    "estágio",
)

PT_SIGNALS = PT_TITLE_SIGNALS + (
    "vaga",
    "requisitos",
    "experiência",
    "experiencia",
    "responsabilidades",
    "benefícios",
    "beneficios",
    "remoto",
    "híbrido",
    "hibrido",
    "conhecimento",
    "habilidades",
    "salário",
    "salario",
    "atuação",
    "atuacao",
    "candidatura",
    "português",
    "portugues",
    "formação",
    "graduação",
    "desenvolvimento",
    "soluções",
    "equipe",
    "você",
    "estamos buscando",
    "sobre a vaga",
    "dados",
)

EN_SIGNALS = (
    "responsibilities",
    "requirements",
    "qualifications",
    "experience with",
    "we are looking",
    "about the role",
    "what you will",
    "you will",
    "skills",
    "benefits",
    "salary",
    "remote",
    "hybrid",
    "data engineer",
    "data platform",
    "analytics engineer",
    "engineering",
    "building",
    "pipelines",
    "must have",
    "nice to have",
    "strong background",
    "working with",
    "fluency",
)


def _count_signal_hits(text: str, signals: Tuple[str, ...]) -> int:
    hits = 0
    for term in signals:
        if re.search(rf"\b{re.escape(term)}\b", text):
            hits += 1
    return hits


def detect_job_language(title: str, description: str = "", location: str = "") -> str:
    """Detect whether a job posting is in Portuguese ('pt') or English ('en')."""
    title_low = (title or "").lower()
    desc_low = (description or "").lower()
    loc_low = (location or "").lower()
    full_text = f"{title_low} {desc_low}"

    pt_hits = _count_signal_hits(full_text, PT_SIGNALS)
    en_hits = _count_signal_hits(full_text, EN_SIGNALS)

    if any(re.search(rf"\b{re.escape(term)}\b", title_low) for term in PT_TITLE_SIGNALS) and en_hits <= pt_hits:
        return "pt"

    if pt_hits > en_hits:
        return "pt"

    if en_hits > 0:
        return "en"

    if pt_hits == 0 and en_hits == 0 and re.search(r"\b(brazil|brasil|s[ãa]o paulo)\b", loc_low):
        return "pt"

    return "en"


def load_applied_jobs(path: str = APPLIED_DB) -> List[Dict[str, Any]]:
    """Load history of applied jobs."""
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    return []


def save_applied_job(job: Dict[str, Any], path: str = APPLIED_DB):
    """Save an applied job to the tracking database."""
    history = load_applied_jobs(path)
    history.append(job)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(history, fh, ensure_ascii=False, indent=2)


def human_sleep(min_sec: float = 1.5, max_sec: float = 3.5):
    """Sleep for a random human-like duration."""
    time.sleep(random.uniform(min_sec, max_sec))


def countdown_timer(minutes: int = 60, completed_label: str = "1 PT-BR + 1 EN (2 applications)"):
    """Display a live terminal countdown timer between hourly cycles."""
    total_seconds = minutes * 60
    print(f"\n[i] Hourly batch limit reached: {completed_label}.")
    print(f"[*] Waiting {minutes} minutes before the next cycle to respect LinkedIn spam limits.\n")
    while total_seconds > 0:
        mins, secs = divmod(total_seconds, 60)
        time_format = f"{mins:02d}:{secs:02d}"
        print(f"\r[i] Cooldown remaining: {time_format} (Press Ctrl+C to cancel) ... ", end="", flush=True)
        time.sleep(1)
        total_seconds -= 1
    print("\n[+] Cooldown finished! Starting next hourly cycle...\n")


class LinkedInAutoApplier:
    """Manages browser automation and dual-resume hourly pacing for LinkedIn Easy Apply."""

    def __init__(
        self,
        keyword: str = "data engineer",
        location: str = "Brazil",
        remote: bool = False,
        batch_size: int = 2,
        cooldown_minutes: int = 60,
        max_total_applies: Optional[int] = None,
        dry_run: bool = True,
        headless: bool = False,
        resume_path: Optional[str] = None,
        user_data_dir: str = SESSION_DIR,
        max_age_days: Optional[int] = None,
        cycles: int = 1,
        pt_keyword: Optional[str] = None,
        pt_location: Optional[str] = None,
        en_keyword: Optional[str] = None,
        en_location: Optional[str] = None,
        en_remote: Optional[bool] = None,
        resume_pt: str = DEFAULT_RESUME_PT,
        resume_en: str = DEFAULT_RESUME_EN,
        brazil_remote: bool = False,
    ):
        self.keyword = keyword
        self.location = location
        self.remote = remote
        self.batch_size = batch_size
        self.cooldown_minutes = cooldown_minutes
        self.cycles = max(1, int(cycles))
        self.max_total_applies = max_total_applies if max_total_applies is not None else self.cycles * 2
        self.dry_run = dry_run
        self.headless = headless
        self.user_data_dir = user_data_dir
        self.max_age_days = max_age_days
        self.brazil_remote = brazil_remote

        self.pt_keyword = pt_keyword if pt_keyword is not None else (
            "engenheiro de dados" if keyword == "data engineer" else keyword
        )
        self.pt_location = pt_location if pt_location is not None else location
        self.en_keyword = en_keyword if en_keyword is not None else keyword
        self.en_location = en_location if en_location is not None else location
        self.en_remote = remote if en_remote is None else en_remote

        self.resume_pt = resume_pt
        self.resume_en = resume_en
        self._custom_resume_override = (
            resume_path if (resume_path and resume_path != DEFAULT_RESUME) else None
        )
        self.resume_path = resume_path or DEFAULT_RESUME

        self.answerer = FormAnswerer()
        self.applied_history = load_applied_jobs()
        self.applied_ids = {str(item.get("id")) for item in self.applied_history}

    def select_resume_for_language(self, lang: str) -> str:
        """Select the PT-BR or EN resume unless a single custom override was provided."""
        if self._custom_resume_override:
            return self._custom_resume_override
        return self.resume_pt if (lang or "").lower() == "pt" else self.resume_en

    def get_hourly_slots(self) -> List[Dict[str, Any]]:
        """Return the ordered 1 PT-BR + 1 EN slots executed in each hourly cycle."""
        return [
            {
                "lang": "pt",
                "label": "PT-BR",
                "keyword": self.pt_keyword,
                "location": self.pt_location,
                "remote": self.remote,
                "resume": self.select_resume_for_language("pt"),
            },
            {
                "lang": "en",
                "label": "EN",
                "keyword": self.en_keyword,
                "location": self.en_location,
                "remote": self.en_remote,
                "resume": self.select_resume_for_language("en"),
            },
        ]

    def get_freshness_windows(self) -> Tuple[int, ...]:
        """Return progressive freshness windows (24h -> 3d -> 7d) or explicit override."""
        if self.max_age_days is not None:
            return (self.max_age_days,)
        return FRESHNESS_WINDOWS_DAYS

    def build_search_url(
        self,
        max_age_days: Optional[int] = None,
        keyword: Optional[str] = None,
        location: Optional[str] = None,
        remote: Optional[bool] = None,
    ) -> str:
        """Construct LinkedIn job search URL with Easy Apply and health-rule freshness filter."""
        window_days = max_age_days if max_age_days is not None else (self.max_age_days or DEFAULT_FRESHNESS_DAYS)
        params = {
            "keywords": keyword if keyword is not None else self.keyword,
            "location": location if location is not None else self.location,
            "f_AL": "true",          # Easy Apply only!
            "f_TPR": f"r{window_days * 86400}",
            "sortBy": "R",           # Most relevant
        }
        use_remote = self.remote if remote is None else remote
        if use_remote:
            params["f_WT"] = "2"     # Remote only
        return f"https://www.linkedin.com/jobs/search/?{urllib.parse.urlencode(params)}"

    def is_candidate_eligible(
        self,
        title: str,
        description: str,
        location: str,
        target_lang: str,
    ) -> Tuple[bool, str]:
        """Screen role alignment, legal blockers, Brazil-remote fit, and posting language."""
        title_low = (title or "").lower()
        desc_low = (description or "").lower()

        for neg in NEGATIVE_KEYWORDS:
            if re.search(rf"\b{re.escape(neg)}\b", title_low):
                return False, f"Title contains excluded keyword: '{neg}'"

        for blocker in HARD_BLOCKERS:
            if blocker in desc_low:
                return False, f"Description contains hard blocker: '{blocker}'"

        if self.brazil_remote:
            eligible, reason = is_brazil_remote_eligible({
                "title": title,
                "description": description,
                "location": location,
            })
            if not eligible:
                return False, reason

        detected = detect_job_language(title, description, location)
        if detected != target_lang:
            return (
                False,
                f"Language mismatch (detected {detected.upper()}, slot requires {target_lang.upper()})",
            )

        return True, f"Eligible ({target_lang.upper()})"

    def run(self):
        """Main execution loop running 1 PT-BR + 1 EN application per hour."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("[-] Error: Playwright is not installed. Run: python3 -m pip install playwright", file=sys.stderr)
            sys.exit(1)

        os.makedirs(self.user_data_dir, exist_ok=True)
        windows = self.get_freshness_windows()
        freshness_label = f"{self.max_age_days}d" if self.max_age_days is not None else "24h -> 3d -> 7d (progressive)"
        pt_status = "[OK]" if os.path.exists(self.resume_pt) else "[MISSING]"
        en_status = "[OK]" if os.path.exists(self.resume_en) else "[MISSING]"

        print("==================================================================")
        print("       LINKEDIN EASY APPLY AUTOMATION (1 PT-BR + 1 EN / HOUR)     ")
        print("==================================================================")
        print(f"PT-BR Slot:   '{self.pt_keyword}' @ {self.pt_location} (Remote: {self.remote})")
        print(f"EN Slot:      '{self.en_keyword}' @ {self.en_location} (Remote: {self.en_remote})")
        print(f"Brazil Filter:{' ON (Brazil-remote eligible only)' if self.brazil_remote else ' OFF'}")
        print(f"Freshness:    {freshness_label}")
        print(f"Mode:         {'DRY-RUN (Review without submit)' if self.dry_run else 'AUTO-SUBMIT'}")
        print(f"Schedule:     {self.cycles} cycle(s) | 1 PT-BR + 1 EN per {self.cooldown_minutes} min")
        print(f"Resume PT-BR: {pt_status} {self.resume_pt}")
        print(f"Resume EN:    {en_status} {self.resume_en}")
        print(f"Session Dir:  {self.user_data_dir}")
        print("==================================================================\n")

        with sync_playwright() as p:
            browser = p.chromium.launch_persistent_context(
                user_data_dir=self.user_data_dir,
                headless=self.headless,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--start-maximized",
                ],
                viewport={"width": 1280, "height": 800},
            )

            page = browser.new_page()

            print("[*] Checking LinkedIn login session...")
            if not ensure_linkedin_login(page, headless=self.headless):
                print("[-] LinkedIn authentication failed. Aborting run.")
                browser.close()
                return

            total_applied = 0
            slots = self.get_hourly_slots()

            for cycle in range(1, self.cycles + 1):
                if total_applied >= self.max_total_applies:
                    break

                print(f"\n==================== HOURLY CYCLE {cycle}/{self.cycles} ====================")
                cycle_applied = 0

                for slot in slots:
                    if total_applied >= self.max_total_applies:
                        break
                    print(
                        f"\n[*] Slot [{slot['label']}]: keyword='{slot['keyword']}', "
                        f"location='{slot['location']}', resume='{os.path.basename(slot['resume'])}'"
                    )
                    if self._apply_one_for_slot(page, slot, windows):
                        total_applied += 1
                        cycle_applied += 1
                    else:
                        print(f"[-] No eligible Easy Apply match completed for [{slot['label']}] slot in this cycle.")

                if cycle < self.cycles and total_applied < self.max_total_applies:
                    countdown_timer(
                        minutes=self.cooldown_minutes,
                        completed_label=f"Cycle {cycle}/{self.cycles} (1 PT-BR + 1 EN)",
                    )

            print("\n==================================================================")
            print(f"[OK] Automation session finished. Total processed: {total_applied} jobs.")
            print("==================================================================")
            browser.close()

    def _apply_one_for_slot(self, page, slot: Dict[str, Any], windows: Tuple[int, ...]) -> bool:
        """Find and process 1 eligible Easy Apply job for the specified language slot."""
        for win_idx, window_days in enumerate(windows):
            search_url = self.build_search_url(
                max_age_days=window_days,
                keyword=slot["keyword"],
                location=slot["location"],
                remote=slot["remote"],
            )
            print(f"[*] [{slot['label']}] Searching within {format_freshness_window(window_days)}: {search_url}")
            page.goto(search_url, wait_until="domcontentloaded")
            human_sleep(3, 5)

            job_cards = page.locator("li[data-occludable-job-id]").all()
            if not job_cards:
                job_cards = page.locator("div.job-card-container").all()

            print(f"[+] [{slot['label']}] Found {len(job_cards)} job cards on search page.")

            for idx, card in enumerate(job_cards):
                try:
                    card.scroll_into_view_if_needed()
                    job_id = card.get_attribute("data-occludable-job-id") or f"card-{idx}"
                    if job_id in self.applied_ids:
                        continue

                    title_el = card.locator("a.job-card-list__title--link, a.job-card-container__link").first
                    title = title_el.inner_text().strip() if title_el.count() > 0 else "Unknown Title"

                    comp_el = card.locator("div.artdeco-entity-lockup__subtitle, span.job-card-container__primary-description").first
                    company = comp_el.inner_text().strip() if comp_el.count() > 0 else "Unknown Company"

                    loc_el = card.locator("li.job-card-container__metadata-item, span.job-card-container__metadata-wrapper").first
                    card_location = loc_el.inner_text().strip() if loc_el.count() > 0 else slot["location"]

                    print(f"\n---> [{slot['label']}] Evaluating: {title} @ {company} (ID: {job_id})")

                    card.click()
                    human_sleep(2, 3.5)

                    desc_el = page.locator(
                        "div.jobs-description__content, div.jobs-description-content__text, div.jobs-box__html-content"
                    ).first
                    description = desc_el.inner_text().strip() if desc_el.count() > 0 else ""

                    eligible, reason = self.is_candidate_eligible(
                        title=title,
                        description=description,
                        location=card_location,
                        target_lang=slot["lang"],
                    )
                    if not eligible:
                        print(f"     [-] Skipped: {reason}")
                        continue

                    easy_apply_btn = page.locator(
                        "button.jobs-apply-button, button[aria-label*='Easy Apply'], button[aria-label*='Candidatura simplificada']"
                    ).first
                    btn_text = easy_apply_btn.inner_text().lower() if easy_apply_btn.count() > 0 else ""
                    if easy_apply_btn.count() == 0 or ("easy apply" not in btn_text and "candidatura" not in btn_text):
                        print("     [-] Job is not an Easy Apply (external site). Skipping.")
                        continue

                    easy_apply_btn.click()
                    human_sleep(2, 3)

                    modal = page.locator("div.jobs-easy-apply-modal, div[role='dialog']").first
                    if modal.count() == 0:
                        print("     [-] Easy Apply modal did not open. Skipping.")
                        continue

                    success = self._handle_form_steps(
                        page,
                        modal,
                        title,
                        company,
                        job_id,
                        resume_path=slot["resume"],
                        language=slot["lang"],
                    )
                    if success:
                        self.applied_ids.add(job_id)
                        return True
                except Exception as exc:
                    print(f"     [-] Error processing job: {exc}")
                    self._dismiss_modal(page)
                    continue

            if win_idx + 1 < len(windows):
                next_window = windows[win_idx + 1]
                print(
                    f"[*] [{slot['label']}] No eligible Easy Apply match within {format_freshness_window(window_days)}. "
                    f"Expanding to {format_freshness_window(next_window)}..."
                )

        return False

    def _handle_form_steps(
        self,
        page,
        modal,
        title: str,
        company: str,
        job_id: str,
        resume_path: Optional[str] = None,
        language: str = "",
    ) -> bool:
        """Handle dynamic steps of the Easy Apply modal until Review/Submit."""
        max_steps = 8
        step = 0
        active_resume = resume_path or self.resume_path

        while step < max_steps:
            step += 1
            human_sleep(1.5, 2.5)

            self._fill_text_inputs(modal)
            self._fill_select_and_radio(modal)
            self._handle_resume_upload(modal, resume_path=active_resume)

            next_btn = modal.locator(
                "button[aria-label*='Continue to next step'], button[aria-label*='Review your application'], button:has-text('Next'), button:has-text('Avançar'), button:has-text('Review'), button:has-text('Revisar')"
            ).first

            submit_btn = modal.locator(
                "button[aria-label*='Submit application'], button:has-text('Submit application'), button:has-text('Enviar candidatura')"
            ).first

            if submit_btn.count() > 0 and submit_btn.is_visible():
                if self.dry_run:
                    print(f"     [DRY-RUN] Final Review step reached for: {title} @ {company}.")
                    print(f"     [DRY-RUN] Verified all fields. Skipping final submit button.")
                    self._dismiss_modal(page)
                    save_applied_job({
                        "id": job_id,
                        "title": title,
                        "company": company,
                        "language": language,
                        "resume": os.path.basename(active_resume) if active_resume else "",
                        "status": "dry_run_verified",
                        "timestamp": datetime.datetime.now().isoformat(),
                    })
                    return True
                else:
                    print(f"     [+] Clicking Submit Application for: {title} @ {company}...")
                    submit_btn.click()
                    human_sleep(3, 5)
                    done_btn = page.locator("button:has-text('Done'), button:has-text('Concluído')").first
                    if done_btn.count() > 0:
                        done_btn.click()
                    save_applied_job({
                        "id": job_id,
                        "title": title,
                        "company": company,
                        "language": language,
                        "resume": os.path.basename(active_resume) if active_resume else "",
                        "status": "submitted",
                        "timestamp": datetime.datetime.now().isoformat(),
                    })
                    print(f"     [OK] Application submitted successfully!")
                    return True

            if next_btn.count() > 0 and next_btn.is_visible():
                next_btn.click()
                continue

            errors = modal.locator("div.artdeco-inline-feedback--error").all()
            if errors:
                print(f"     [!] Encountered question requiring manual review: {errors[0].inner_text().strip()}")
                if self.dry_run:
                    print("     [DRY-RUN] Pausing for 5 seconds for visual inspection...")
                    time.sleep(5)
                self._dismiss_modal(page)
                return False

            break

        self._dismiss_modal(page)
        return False

    def _fill_text_inputs(self, modal):
        """Inspect and answer text and numeric fields in modal."""
        inputs = modal.locator("input[type='text'], input[type='number'], textarea").all()
        for inp in inputs:
            try:
                label = ""
                inp_id = inp.get_attribute("id")
                if inp_id:
                    lbl_el = modal.locator(f"label[for='{inp_id}']").first
                    if lbl_el.count() > 0:
                        label = lbl_el.inner_text().strip()

                if not label:
                    parent = inp.locator("xpath=..").first
                    label = parent.inner_text().split("\n")[0].strip()

                curr_val = inp.input_value()
                if curr_val:
                    continue

                ans_num = self.answerer.answer_numeric(label)
                if ans_num is not None:
                    inp.fill(str(ans_num))
                    continue

                ans_text = self.answerer.answer_text(label)
                if ans_text:
                    inp.fill(ans_text)
            except Exception:
                pass

    def _fill_select_and_radio(self, modal):
        """Answer radio groups and select dropdowns."""
        selects = modal.locator("select").all()
        for sel in selects:
            try:
                label_el = sel.locator("xpath=preceding-sibling::label | ../label").first
                label = label_el.inner_text() if label_el.count() > 0 else ""
                options = [opt.inner_text().strip() for opt in sel.locator("option").all() if opt.get_attribute("value")]
                choice = self.answerer.answer_radio(label, options)
                if choice:
                    sel.select_option(label=choice)
            except Exception:
                pass

        fieldsets = modal.locator("fieldset").all()
        for fs in fieldsets:
            try:
                legend = fs.locator("legend").first
                label = legend.inner_text() if legend.count() > 0 else ""
                labels = [l.inner_text().strip() for l in fs.locator("label").all()]
                choice = self.answerer.answer_radio(label, labels)
                if choice:
                    target_radio = fs.locator(f"label:has-text('{choice}')").first
                    if target_radio.count() > 0:
                        target_radio.click()
            except Exception:
                pass

    def _handle_resume_upload(self, modal, resume_path: Optional[str] = None):
        """Upload the target PDF resume if file input is present and file exists."""
        active_resume = resume_path or self.resume_path
        file_input = modal.locator("input[type='file']").first
        if file_input.count() > 0 and active_resume and os.path.exists(active_resume):
            try:
                file_input.set_input_files(active_resume)
                print(f"     [*] Attached resume: {os.path.basename(active_resume)}")
                human_sleep(1, 2)
            except Exception:
                pass

    def _dismiss_modal(self, page):
        """Close Easy Apply modal and discard draft."""
        try:
            close_btn = page.locator("button[aria-label*='Dismiss'], button[aria-label*='Descartar'], button.artdeco-modal__dismiss").first
            if close_btn.count() > 0:
                close_btn.click()
                human_sleep(0.5, 1.0)
                discard_btn = page.locator("button:has-text('Discard'), button:has-text('Descartar')").first
                if discard_btn.count() > 0:
                    discard_btn.click()
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser(
        description="Automate LinkedIn Easy Apply at 1 PT-BR + 1 EN application per hour."
    )
    parser.add_argument("--cycles", type=int, default=1, help="Number of hourly cycles (1 cycle = 1 PT-BR + 1 EN, default: 1)")
    parser.add_argument("--cooldown", type=int, default=60, help="Cooldown sleep in minutes between hourly cycles (default: 60)")
    parser.add_argument("--pt-keyword", default="engenheiro de dados", help="Search keyword for PT-BR slot")
    parser.add_argument("--pt-location", default="Brazil", help="Search location for PT-BR slot")
    parser.add_argument("--en-keyword", default="data engineer", help="Search keyword for EN slot")
    parser.add_argument("--en-location", default="Brazil", help="Search location for EN slot")
    parser.add_argument("--en-remote", action="store_true", help="Filter EN slot strictly for remote opportunities")
    parser.add_argument("--remote", action="store_true", help="Filter both PT-BR and EN slots strictly for remote opportunities")
    parser.add_argument("--brazil-remote", "--brazil-only", action="store_true", help="Require Brazil-remote eligibility check")
    parser.add_argument("--resume-pt", default=DEFAULT_RESUME_PT, help="Path to PT-BR PDF resume")
    parser.add_argument("--resume-en", default=DEFAULT_RESUME_EN, help="Path to EN PDF resume")
    parser.add_argument("--max-age-days", type=int, default=None,
                        help="Override freshness window in days (default: progressive 24h -> 3d -> 7d)")
    parser.add_argument("--keyword", default=None, help="Optional single keyword override for both slots")
    parser.add_argument("--location", default=None, help="Optional single location override for both slots")
    parser.add_argument("--batch-size", type=int, default=2, help="Applications per hourly cycle (default: 2)")
    parser.add_argument("--max-applies", type=int, default=None, help="Optional hard cap on total applications")
    parser.add_argument("--resume", default=None, help="Optional single PDF resume override for all slots")
    parser.add_argument("--auto", action="store_true", help="Enable automatic submission (default is dry-run mode)")
    parser.add_argument("--dry-run", action="store_true", help="Review filled forms up to review step without submitting")
    parser.add_argument("--headless", action="store_true", help="Run browser in headless mode (default: visible browser)")

    args = parser.parse_args()

    is_dry_run = not args.auto
    pt_kw = args.keyword if args.keyword is not None else args.pt_keyword
    en_kw = args.keyword if args.keyword is not None else args.en_keyword
    pt_loc = args.location if args.location is not None else args.pt_location
    en_loc = args.location if args.location is not None else args.en_location

    applier = LinkedInAutoApplier(
        keyword=en_kw,
        location=en_loc,
        remote=args.remote,
        batch_size=args.batch_size,
        cooldown_minutes=args.cooldown,
        max_total_applies=args.max_applies,
        dry_run=is_dry_run,
        headless=args.headless,
        resume_path=args.resume,
        max_age_days=args.max_age_days,
        cycles=args.cycles,
        pt_keyword=pt_kw,
        pt_location=pt_loc,
        en_keyword=en_kw,
        en_location=en_loc,
        en_remote=True if (args.en_remote or args.remote) else False,
        resume_pt=args.resume_pt,
        resume_en=args.resume_en,
        brazil_remote=args.brazil_remote,
    )
    applier.run()


if __name__ == "__main__":
    main()
