#!/usr/bin/env python3
"""Auto-collect jobs from public ATS and career pages for a list of companies.

This module is intentionally source-agnostic: it accepts company names, discovers
public job postings via common ATS patterns, normalizes them into the same metadata
shape used by search_jobs.py, and stores them locally as JSON.

Example:
    python3 collect_jobs.py --companies companies.txt
    python3 collect_jobs.py --company "Databricks" --company "Microsoft"
"""

import argparse
import json
import os
from datetime import datetime, timezone
from typing import Dict, Iterable, List

from ats import detect_from_url, fetch, probe
from search_jobs import normalize_job

AQUI = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(AQUI, "jobs.json")


def _slugify_company(name: str) -> str:
    value = (name or "").strip().lower()
    value = value.replace("&", " and ")
    value = ''.join(ch if ch.isalnum() or ch in "-_. " else " " for ch in value)
    value = value.replace(" ", "-")
    value = value.strip("-_. ")
    return value or "company"


def _guess_company_urls(company_name: str) -> List[str]:
    slug = _slugify_company(company_name)
    candidates = []
    ats_candidates = [
        f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
        f"https://api.lever.co/v0/postings/{slug}?mode=json",
        f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true",
        f"https://{slug}.recruitee.com/api/offers/",
        f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100",
        f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true",
        f"https://{slug}.jobs.personio.de/search.json",
        f"https://www.linkedin.com/company/{slug}/jobs/",
        f"https://careers.{slug}.com/",
    ]
    for candidate in ats_candidates:
        candidates.append(candidate)
    return candidates


def public_job_fetcher(company_name: str):
    """Try common public ATS endpoints for a company and return normalized job data."""
    slug = _slugify_company(company_name)
    hits = {}
    for provider_name in ["greenhouse", "lever", "ashby", "recruitee", "smartrecruiters", "workable", "personio"]:
        try:
            jobs = fetch(provider_name, slug, detalhes=True)
            if jobs:
                hits[provider_name] = jobs
        except Exception:
            continue

    if not hits:
        return []

    all_jobs = []
    for provider_name, jobs in hits.items():
        for item in jobs:
            if not isinstance(item, dict):
                continue
            normalized = {
                "id": item.get("url") or f"{provider_name}-{slug}-{len(all_jobs)}",
                "title": item.get("title") or "Unknown role",
                "company": company_name,
                "location": item.get("location") or "Unknown",
                "url": item.get("url") or "",
                "source": provider_name,
                "source_name": provider_name,
                "status": "active",
                "posted_at": item.get("posted") or datetime.now(timezone.utc).date().isoformat(),
                "scraped_at": datetime.now(timezone.utc).date().isoformat(),
                "description": item.get("body") or "",
                "days_since_first_seen": 0,
                "is_draft": False,
                "reposted": False,
            }
            all_jobs.append(normalized)

    deduped = []
    seen = set()
    for job in all_jobs:
        key = job.get("url") or job.get("title")
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(job)
    return deduped


def collect_jobs_for_companies(
    companies: Iterable[str],
    fetcher=None,
    keyword: str = "",
    location: str = "",
):
    """Collect jobs for a list of companies and return normalized metadata records."""
    if fetcher is None:
        fetcher = public_job_fetcher

    collected = []
    for company in companies:
        company_name = (company or "").strip()
        if not company_name:
            continue
        try:
            jobs = fetcher(company_name)
        except Exception:
            jobs = []

        if isinstance(jobs, dict):
            flattened = []
            for provider_jobs in jobs.values():
                if isinstance(provider_jobs, list):
                    flattened.extend(provider_jobs)
            jobs = flattened

        for job in jobs:
            if not isinstance(job, dict):
                continue
            normalized = normalize_job(job)
            normalized["company"] = company_name
            normalized["source"] = normalized.get("source") or "public-career-page"
            searchable = " ".join(
                str(normalized.get(field) or "")
                for field in ("title", "company", "location", "description")
            ).lower()
            if keyword and keyword.lower() not in searchable:
                continue
            if location and location.lower() not in searchable:
                continue
            collected.append(normalized)
    return collected


def _save_jobs(jobs: List[Dict], path: str = DB_PATH):
    existing = []
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                existing = json.load(fh)
        except Exception:
            existing = []
    if not isinstance(existing, list):
        existing = []

    merged = existing[:]
    seen = {item.get("id") or item.get("url") or item.get("title") for item in existing}
    for job in jobs:
        key = job.get("id") or job.get("url") or job.get("title")
        if key in seen:
            continue
        seen.add(key)
        merged.append(job)

    with open(path, "w", encoding="utf-8") as fh:
        json.dump(merged, fh, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description="Collect public job listings for a company list.")
    parser.add_argument("--company", action="append", default=[], help="Company name to search.")
    parser.add_argument("--companies", default="", help="Path to a file containing one company name per line.")
    parser.add_argument("--output", default=DB_PATH, help="Where to save the collected jobs JSON.")
    parser.add_argument("--keyword", default="", help="Keep jobs whose metadata contains this keyword.")
    parser.add_argument("--location", default="", help="Keep jobs whose metadata contains this location.")
    parser.add_argument(
        "--postgres-url",
        default=os.environ.get("DATABASE_URL", ""),
        help="Optional PostgreSQL URL. Run schema.sql before the first collection.",
    )
    parser.add_argument(
        "--include-linkedin",
        action="store_true",
        help="Also scrape LinkedIn for these companies enforcing health rules.",
    )
    args = parser.parse_args()

    names = []
    names.extend(args.company)
    if args.companies:
        if os.path.exists(args.companies):
            with open(args.companies, encoding="utf-8") as fh:
                names.extend(line.strip() for line in fh if line.strip())
        else:
            raise SystemExit(f"Company list file not found: {args.companies}")

    if not names:
        raise SystemExit("No companies provided. Use --company or --companies.")

    jobs = collect_jobs_for_companies(
        names,
        keyword=args.keyword,
        location=args.location,
    )

    if args.include_linkedin:
        from linkedin_scraper import scrape_for_companies
        print(f"Collecting from LinkedIn for {len(names)} companies...")
        linkedin_jobs = scrape_for_companies(
            names,
            keyword=args.keyword or "data engineer",
            location=args.location or "Brazil",
            limit_per_company=5,
        )
        jobs.extend(linkedin_jobs)

    _save_jobs(jobs, path=args.output)
    if args.postgres_url:
        from storage import upsert_jobs

        upsert_jobs(args.postgres_url, jobs)
    print(f"Collected {len(jobs)} jobs for {len(names)} companies.")
    for job in jobs[:5]:
        print(f"- {job.get('title')} | {job.get('company')} | {job.get('location')}")


if __name__ == "__main__":
    main()
