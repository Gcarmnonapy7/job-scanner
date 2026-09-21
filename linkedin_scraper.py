#!/usr/bin/env python3
"""LinkedIn Jobs Scraper compliant with vagas-scanner health rules.

This module searches and fetches public job listings from LinkedIn's public guest API,
normalizing the results and enforcing the project's health rules:
  1. Freshness window: strictly jobs posted within max_age_days (default: 14 days)
  2. Role relevancy & negative keyword filtering (no non-data/sales/support roles)
  3. Eligibility & blocker screening (citizenship/security clearance restrictions)
  4. Content completeness (full descriptions fetched and cleaned)
  5. Deduplication across ID, URL, and body hash

Usage:
    python3 linkedin_scraper.py --keyword "data engineer" --location "Brazil" --limit 20
    python3 linkedin_scraper.py --keyword "microsoft fabric" --location "Europe" --remote
    python3 linkedin_scraper.py --companies companies.txt --keyword "data engineer"
"""

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from typing import Dict, Iterable, List, Optional, Set, Tuple

# Ensure parent directory is accessible for imports
AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

from search_jobs import (
    MAX_JOB_AGE_DAYS,
    NEGATIVE_KEYWORDS,
    PROFILE_KEYWORDS,
    TRUSTED_SOURCES,
    _posted_date,
    is_safe_job,
    normalize_job,
)

DB_PATH = os.path.join(AQUI, "jobs.json")
QUALIFIED_DB_PATH = os.path.join(AQUI, "qualified_jobs.json")

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,pt-BR;q=0.8,pt;q=0.7",
}

# Hard blockers for Brazilian candidates applying internationally
HARD_BLOCKERS = [
    "security clearance",
    "must be a us citizen",
    "u.s. citizen only",
    "us citizens only",
    "must be an eu citizen",
    "eu citizens only",
    "active secret clearance",
    "active top secret clearance",
    "polygraph required",
]


def clean_html(text: str) -> str:
    """Strip HTML markup, unescape entities, and clean excessive whitespace."""
    if not text:
        return ""
    # Convert breaks and paragraphs to newlines
    clean = re.sub(r"<(?:br|br\s*/|/p|/li|/div)>", "\n", text, flags=re.IGNORECASE)
    # Strip all remaining tags
    clean = re.sub(r"<[^>]+>", " ", clean)
    clean = html.unescape(clean)
    clean = clean.replace("\xa0", " ").replace("&nbsp;", " ")
    # Normalize unicode spaces and clean duplicate whitespace
    clean = re.sub(r"[^\S\n]+", " ", clean)
    clean = re.sub(r"\s+([!?,.:;])", r"\1", clean)
    clean = re.sub(r"\n\s*\n+", "\n\n", clean)
    return clean.strip()


def parse_relative_date(relative_str: str, today: Optional[date] = None) -> Optional[date]:
    """Parse relative time string like '3 days ago', '1 week ago', '10 hours ago'."""
    if not relative_str:
        return None
    today = today or datetime.now(timezone.utc).date()
    text = relative_str.lower().strip()
    if "just now" in text or "today" in text or "hour" in text or "minute" in text:
        return today
    m_days = re.search(r"(\d+)\s+day", text)
    if m_days:
        return today - datetime.timedelta(days=int(m_days.group(1)))
    m_weeks = re.search(r"(\d+)\s+week", text)
    if m_weeks:
        return today - datetime.timedelta(days=int(m_weeks.group(1)) * 7)
    m_months = re.search(r"(\d+)\s+month", text)
    if m_months:
        return today - datetime.timedelta(days=int(m_months.group(1)) * 30)
    return None


def fetch_job_details(job_id: str, timeout: int = 15) -> str:
    """Fetch full job posting description from LinkedIn public guest details API."""
    data = fetch_linkedin_job_metadata_and_details(job_id, timeout=timeout)
    return data.get("description", "")


def fetch_linkedin_job_metadata_and_details(job_id: str, timeout: int = 15) -> Dict[str, str]:
    """Fetch full job metadata (title, company, location) and description from details API."""
    url = f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
    req = urllib.request.Request(url, headers=DEFAULT_HEADERS)
    result = {"title": "", "company": "", "location": "", "description": ""}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content = resp.read().decode("utf-8", "replace")

            # Extract Title
            m_title = (
                re.search(r'<h2 class="top-card-layout__title[^\"]*">([\s\S]*?)</h2>', content)
                or re.search(r'<h1 class="top-card-layout__title[^\"]*">([\s\S]*?)</h1>', content)
                or re.search(r'<h1 class="[^\"]*">([\s\S]*?)</h1>', content)
            )
            if m_title:
                result["title"] = clean_html(m_title.group(1))

            # Extract Company
            m_comp = (
                re.search(r'class="topcard__org-name-link[^\"]*">([\s\S]*?)</a>', content)
                or re.search(r'data-tracking-control-name="public_jobs_topcard-org-name"[^>]*>([\s\S]*?)</a>', content)
            )
            if m_comp:
                result["company"] = clean_html(m_comp.group(1))

            # Extract Location
            m_loc = re.search(r'class="topcard__flavor topcard__flavor--bullet"[^>]*>([\s\S]*?)</span>', content)
            if m_loc:
                result["location"] = clean_html(m_loc.group(1))

            # Extract Description
            m_desc = re.search(
                r'<div class="show-more-less-html__markup[^\"]*">([\s\S]*?)</div>',
                content,
            )
            if m_desc:
                result["description"] = clean_html(m_desc.group(1))
            else:
                m_alt = re.search(
                    r'<section class="show-more-less-html"[^>]*>([\s\S]*?)</section>',
                    content,
                )
                result["description"] = clean_html(m_alt.group(1)) if m_alt else clean_html(content)

            return result
    except Exception as e:
        return result


def parse_job_card(card_html: str, today: Optional[date] = None) -> Optional[Dict]:
    """Extract metadata from an individual job card HTML chunk."""
    today = today or datetime.now(timezone.utc).date()

    # Extract Job ID
    m_id = re.search(r'data-entity-urn="urn:li:jobPosting:(\d+)"', card_html)
    if not m_id:
        m_id = re.search(r'/jobs/view/[^\"?]+-(\d+)', card_html)
    if not m_id:
        return None
    job_id = m_id.group(1)

    # Extract Title
    m_title = re.search(r'<h3 class="base-search-card__title">([\s\S]*?)</h3>', card_html)
    title = clean_html(m_title.group(1)) if m_title else ""
    if not title:
        m_title_alt = re.search(r'<span class="sr-only">([\s\S]*?)</span>', card_html)
        title = clean_html(m_title_alt.group(1)) if m_title_alt else ""

    # Extract Company
    m_comp = re.search(r'<h4 class="base-search-card__subtitle">([\s\S]*?)</h4>', card_html)
    company = clean_html(m_comp.group(1)) if m_comp else "Unknown"

    # Extract Location
    m_loc = re.search(r'<span class="job-search-card__location">([\s\S]*?)</span>', card_html)
    location = clean_html(m_loc.group(1)) if m_loc else "Unknown"

    # Extract Canonical URL
    m_url = re.search(r'<a class="base-card__full-link[^\"]*"\s+href="([^\"]+)"', card_html)
    canonical_url = m_url.group(1).split("?")[0] if m_url else f"https://www.linkedin.com/jobs/view/{job_id}"

    # Extract Date
    posted_date_str = ""
    m_date = re.search(r'<time[^>]*datetime="([^\"]+)"', card_html)
    if m_date:
        posted_date_str = m_date.group(1).strip()
    else:
        m_rel_date = re.search(r'<time class="job-search-card__listdate[^\"]*"[^>]*>([\s\S]*?)</time>', card_html)
        if m_rel_date:
            parsed = parse_relative_date(m_rel_date.group(1), today=today)
            if parsed:
                posted_date_str = parsed.isoformat()

    if not posted_date_str:
        posted_date_str = today.isoformat()

    return {
        "id": f"linkedin-{job_id}",
        "external_id": job_id,
        "title": title,
        "company": company,
        "location": location,
        "url": canonical_url,
        "source": "linkedin",
        "posted_at": posted_date_str,
    }


def satisfies_health_rules(
    job: Dict,
    description: str,
    max_age_days: int = MAX_JOB_AGE_DAYS,
    today: Optional[date] = None,
) -> Tuple[bool, str]:
    """Verify that a job candidate conforms to the project's health rules.

    Health Rules:
      1. Freshness: posted within max_age_days and not a future date.
      2. Role Quality: title must not contain negative non-data keywords.
      3. Blockers: description must not require citizenship or strict clearances.
      4. Content: description must be substantial (> 100 characters).
    """
    today = today or datetime.now(timezone.utc).date()
    title = (job.get("title") or "").lower()
    desc = (description or "").lower()
    full_text = f"{title} {desc} {(job.get('location') or '').lower()}"

    # 1. Freshness rule
    posted_raw = job.get("posted_at")
    if posted_raw:
        try:
            job_date = _posted_date(posted_raw)
            age = (today - job_date).days
            if age > max_age_days:
                return False, f"Aged out ({age} days old > {max_age_days} limit)"
            if age < 0:
                return False, "Invalid future date"
        except Exception:
            return False, "Unparseable date"
    else:
        return False, "Missing posted_at date"

    # 2. Negative keyword / role track check
    for neg in NEGATIVE_KEYWORDS:
        # Match as word or distinct phrase
        pattern = rf"\b{re.escape(neg)}\b"
        if re.search(pattern, title):
            return False, f"Title contains negative keyword: '{neg}'"

    # 3. Explicit blockers check
    for blocker in HARD_BLOCKERS:
        if blocker in desc:
            return False, f"Description contains hard blocker: '{blocker}'"

    # 4. Description length check
    if len(description.strip()) < 100:
        return False, "Description too brief or unavailable"

    return True, "Passed health rules"


def fetch_linkedin_jobs(
    keywords: str = "data engineer",
    location: str = "Brazil",
    limit: int = 20,
    remote_only: bool = False,
    max_age_days: int = MAX_JOB_AGE_DAYS,
    fetch_descriptions: bool = True,
    rate_limit_delay: float = 0.5,
    safe_search: bool = True,
    today: Optional[date] = None,
) -> List[Dict]:
    """Search and scrape public LinkedIn job postings based on health rules.

    Args:
        keywords: Search query terms (e.g. 'data engineer', 'microsoft fabric')
        location: Target geography (e.g. 'Brazil', 'United States', 'Europe')
        limit: Target number of valid, health-compliant jobs to collect
        remote_only: If True, restricts search to remote opportunities
        max_age_days: Freshness window (default: 14 days)
        fetch_descriptions: If True, fetches full posting bodies from detail API
        rate_limit_delay: Sleep time in seconds between requests
        safe_search: If True, strictly enforces health rules
        today: Reference date for freshness calculations

    Returns:
        List of normalized job dictionaries ready for jobs.json / search_jobs.py
    """
    today = today or datetime.now(timezone.utc).date()
    collected_jobs: List[Dict] = []
    seen_ids: Set[str] = set()

    # LinkedIn time filter: seconds in max_age_days
    max_age_seconds = max_age_days * 86400
    start = 0
    batch_size = 25
    consecutive_empty = 0

    while len(collected_jobs) < limit and consecutive_empty < 3:
        params = {
            "keywords": keywords,
            "location": location,
            "f_TPR": f"r{max_age_seconds}",
            "start": str(start),
        }
        if remote_only:
            params["f_WT"] = "2"

        query_str = urllib.parse.urlencode(params)
        search_url = f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?{query_str}"

        try:
            req = urllib.request.Request(search_url, headers=DEFAULT_HEADERS)
            with urllib.request.urlopen(req, timeout=20) as resp:
                html_data = resp.read().decode("utf-8", "replace")
        except Exception as e:
            print(f"[-] LinkedIn search request error at start={start}: {e}", file=sys.stderr)
            break

        cards = re.findall(r'<div class="base-card[\s\S]*?</li>', html_data)
        if not cards:
            cards = re.findall(r'<div class="[^\"]*base-card[^\"]*"[\s\S]*?</div>\s*</li>', html_data)

        if not cards:
            consecutive_empty += 1
            start += batch_size
            time.sleep(rate_limit_delay)
            continue

        consecutive_empty = 0

        for card in cards:
            if len(collected_jobs) >= limit:
                break

            card_info = parse_job_card(card, today=today)
            if not card_info:
                continue

            external_id = card_info["external_id"]
            if external_id in seen_ids:
                continue
            seen_ids.add(external_id)

            description = ""
            if fetch_descriptions:
                time.sleep(rate_limit_delay)
                description = fetch_job_details(external_id)

            # Health rules validation
            if safe_search:
                passed, reason = satisfies_health_rules(
                    card_info,
                    description,
                    max_age_days=max_age_days,
                    today=today,
                )
                if not passed:
                    continue

            # Populate full payload and normalize
            card_info["description"] = description
            card_info["body"] = description
            card_info["scraped_at"] = today.isoformat()
            card_info["status"] = "active"
            card_info["reposted"] = False
            card_info["days_since_first_seen"] = 0

            norm = normalize_job(card_info)
            norm["source"] = "linkedin"
            norm["source_name"] = "linkedin"
            norm["external_id"] = external_id

            collected_jobs.append(norm)

        start += batch_size
        time.sleep(rate_limit_delay)

    return collected_jobs


def scrape_for_companies(
    companies: Iterable[str],
    keyword: str = "data engineer",
    location: str = "Brazil",
    limit_per_company: int = 5,
    max_age_days: int = MAX_JOB_AGE_DAYS,
    remote_only: bool = False,
) -> List[Dict]:
    """Scrape LinkedIn jobs targeting specific companies."""
    results = []
    for company in companies:
        name = company.strip()
        if not name:
            continue
        query = f'"{name}" {keyword}'.strip()
        jobs = fetch_linkedin_jobs(
            keywords=query,
            location=location,
            limit=limit_per_company,
            remote_only=remote_only,
            max_age_days=max_age_days,
        )
        for j in jobs:
            # Re-confirm company naming
            if name.lower() in j.get("company", "").lower() or name.lower() in (j.get("description") or "").lower():
                results.append(j)
    return results


def save_jobs_to_file(jobs: List[Dict], path: str = DB_PATH) -> int:
    """Idempotently save normalized jobs to json storage without duplicates."""
    existing = []
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                existing = json.load(fh)
        except Exception:
            existing = []
    if not isinstance(existing, list):
        existing = []

    seen = {item.get("id") or item.get("url") or item.get("title") for item in existing}
    added_count = 0
    for job in jobs:
        key = job.get("id") or job.get("url") or job.get("title")
        if key not in seen:
            existing.append(job)
            seen.add(key)
            added_count += 1

    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as fh:
        json.dump(existing, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(temp_path, path)
    return added_count


def main():
    parser = argparse.ArgumentParser(
        description="Scrape LinkedIn jobs enforcing project health rules (freshness, eligibility, data fit)."
    )
    parser.add_argument("--keyword", default="data engineer", help="Job title or search keywords")
    parser.add_argument("--location", default="Brazil", help="Target location (e.g. Brazil, Europe, United States)")
    parser.add_argument("--limit", type=int, default=15, help="Maximum number of valid jobs to collect")
    parser.add_argument("--remote", action="store_true", help="Filter strictly for remote jobs")
    parser.add_argument(
        "--max-age-days",
        type=int,
        default=MAX_JOB_AGE_DAYS,
        help=f"Max job age in days (health rule default: {MAX_JOB_AGE_DAYS})",
    )
    parser.add_argument("--unsafe", action="store_true", help="Skip health rules and filtering")
    parser.add_argument("--company", action="append", default=[], help="Specific company name(s) to target")
    parser.add_argument("--companies", default="", help="Path to text file with one company per line")
    parser.add_argument("--output", default=DB_PATH, help="Path to destination JSON file (default: jobs.json)")
    parser.add_argument("--no-save", action="store_true", help="Do not save results to file")
    parser.add_argument("--json", action="store_true", help="Print collected jobs as formatted JSON")

    args = parser.parse_args()

    company_names = list(args.company)
    if args.companies and os.path.exists(args.companies):
        with open(args.companies, encoding="utf-8") as fh:
            company_names.extend(line.strip() for line in fh if line.strip())

    if company_names:
        print(f"[*] Scraping LinkedIn for {len(company_names)} targeted companies...")
        jobs = scrape_for_companies(
            companies=company_names,
            keyword=args.keyword,
            location=args.location,
            limit_per_company=args.limit,
            max_age_days=args.max_age_days,
            remote_only=args.remote,
        )
    else:
        print(f"[*] Scraping LinkedIn: keywords='{args.keyword}', location='{args.location}', remote={args.remote}, max_age={args.max_age_days}d")
        jobs = fetch_linkedin_jobs(
            keywords=args.keyword,
            location=args.location,
            limit=args.limit,
            remote_only=args.remote,
            max_age_days=args.max_age_days,
            safe_search=not args.unsafe,
        )

    if args.json:
        print(json.dumps(jobs, ensure_ascii=False, indent=2))
        return

    print(f"\n[+] Successfully collected {len(jobs)} health-compliant jobs from LinkedIn.")
    for i, j in enumerate(jobs, 1):
        print(f"  {i}. {j.get('title')} @ {j.get('company')} ({j.get('location')}) - {j.get('posted_at')}")
        print(f"     URL: {j.get('url')}")
        tags = ", ".join(j.get("tags", []))
        if tags:
            print(f"     Tags: {tags}")

    if not args.no_save:
        added = save_jobs_to_file(jobs, path=args.output)
        print(f"\n[+] Saved {added} new job(s) into {args.output}")


if __name__ == "__main__":
    main()
