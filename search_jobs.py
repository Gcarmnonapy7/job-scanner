#!/usr/bin/env python3
"""Personal job finder for Gabriel Carmona.

This project is intentionally not tied to a single ATS or public API. Instead, it
stores job metadata and lifecycle information in a local database so the user can:

- search jobs from any source
- prioritize jobs posted within 24 hours, expanding to 3 days and then 7 days max if needed
- mark items as draft / active / reposted / rejected
- generate AI-ready prompt payloads to tailor a resume to each role

It is built around a Data Engineer profile targeting Brazil, US/Canada, and Europe.
"""

import argparse
import json
import os
import re
from datetime import date, datetime, timezone
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

try:
    from remote_filter import BRAZIL_REMOTE_DISQUALIFIERS, is_brazil_remote_eligible
except ImportError:
    BRAZIL_REMOTE_DISQUALIFIERS = [
        r"\b(?:u\.?s\.?|united states) only\b",
        r"\bmust reside in (?:the )?(?:us|united states|canada|uk|united kingdom|europe|germany|france|netherlands)\b",
        r"\bmust be located in (?:the )?(?:us|united states|canada|uk|united kingdom|europe)\b",
        r"\b(?:us|canada|uk|eu) remote only\b",
        r"\bcontinental us only\b",
        r"\bcanadian residents? only\b",
        r"\buk residents? only\b",
        r"\b(?:us|eu|canadian) citizens? only\b",
        r"\bactive (?:secret|top secret) clearance\b",
        r"\bhybrid\b.*\b(?:london|berlin|new york|san francisco|toronto|paris|amsterdam|dublin)\b",
    ]

    def is_brazil_remote_eligible(job: Dict) -> Tuple[bool, str]:
        title = str(job.get("title") or "").lower()
        location = str(job.get("location") or "").lower()
        description = str(job.get("description") or job.get("body") or "").lower()
        full_text = f"{title} {location} {description}"

        for pattern in BRAZIL_REMOTE_DISQUALIFIERS:
            if re.search(pattern, full_text):
                return False, f"Disqualified: '{pattern}'"

        is_remote = (
            bool(job.get("remoto"))
            or bool(job.get("remote"))
            or str(job.get("workplace_type") or "").lower() in ("remote", "telecommute")
            or bool(re.search(r"\b(remote|remoto|work from anywhere|anywhere in the world|work from home|telecommute|home office)\b", full_text))
        )
        if not is_remote:
            if re.search(r"\b(brazil|brasil|s[ãa]o paulo)\b", location):
                return True, "Local Brazil / São Paulo position"
            return False, "Not a remote or Brazil-based role"

        if re.search(r"\b(brazil|brasil|s[ãa]o paulo|rio de janeiro|curitiba|belo horizonte|porto alegre|florian[óo]polis|recife|salvador|campinas)\b", location) or re.search(r"\b(brazil|brasil)\b", title):
            return True, "Direct Brazil remote"

        if re.search(r"\b(latam|latin america|am[ée]rica latina|south america|am[ée]rica do sul|americas|remote - americas|western hemisphere)\b", full_text):
            return True, "Latin America / Americas remote"

        if re.search(r"\b(work from anywhere|anywhere in the world|global remote|remote worldwide|worldwide remote|remote (?:anywhere|globally)|any location|all locations|worldwide)\b", full_text):
            return True, "Worldwide / Global remote"

        if re.search(r"\b(hires? (?:from|in) brazil|brazilian (?:candidates?|engineers?)|contractor (?:in|from) brazil|via deel|via remote\.com|via oyster|contrato pj|clt)\b", full_text):
            return True, "Brazil-compatible international contractor/employment"

        return False, "Remote, but lacks explicit Brazil/LatAm/Global eligibility"

AQUI = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(AQUI, "jobs.json")
QUALIFIED_DB_PATH = os.path.join(AQUI, "qualified_jobs.json")
DEFAULT_SOURCE_DIRS = [
    os.path.join(AQUI, "sources"),
    os.path.join(AQUI, "imports"),
    os.path.join(AQUI, "jobs"),
]

PROFILE_KEYWORDS = {
    "python_sql": ["python", "sql", "pandas", "spark", "pyspark"],
    "data_engineering": ["data engineer", "data platform", "etl", "elt", "warehouse", "lakehouse", "pipeline", "dbt", "airflow", "data integration"],
    "fabric_azure": ["fabric", "azure", "data factory", "synapse", "databricks", "kusto", "power bi"],
    "analytics": ["power bi", "dashboard", "reporting", "semantic model", "kql", "fabric"],
    "consulting": ["consultant", "enterprise", "customer", "platform", "modern data", "data engineering"],
}

NEGATIVE_KEYWORDS = [
    "frontend", "react", "ios", "android", "mobile", "game developer", "embedded",
    "machine learning engineer", "ai engineer", "support engineer", "customer success",
    "sales engineer", "presales", "implementation engineer"
]

FRESHNESS_WINDOWS_DAYS = (1, 3, 7)  # 24h -> 3 days -> 7 days
DEFAULT_FRESHNESS_DAYS = 1
MAX_JOB_AGE_DAYS = 7


def format_freshness_window(days: int) -> str:
    """Return a readable label for a freshness window in days."""
    if days <= 1:
        return "24h (1 day)"
    return f"{days} days"
TRUSTED_SOURCES = {
    "ashby",
    "arbeitnow",
    "greenhouse",
    "himalayas",
    "lever",
    "linkedin",
    "personio",
    "recruitee",
    "remoteok",
    "remotive",
    "smartrecruiters",
    "workable",
}


def _read_json_records(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        if isinstance(payload.get("jobs"), list):
            return payload["jobs"]
        return list(payload.values())
    return []


def load_jobs(path: str = DB_PATH, source_dir: str = None, include_defaults: Optional[bool] = None):
    """Load jobs from the main database, then merge in any JSON files found in source folders.

    This keeps the project practical: you do not need to manually copy every new job into
    jobs.json. Any local JSON file dropped into a default source folder is picked up.
    """
    if include_defaults is None:
        include_defaults = (path == DB_PATH)

    candidates = []
    if path and os.path.exists(path):
        candidates.append(path)

    dirs_to_scan = []
    if source_dir:
        dirs_to_scan.append(source_dir)
    if include_defaults:
        for candidate_dir in DEFAULT_SOURCE_DIRS:
            if candidate_dir not in dirs_to_scan:
                dirs_to_scan.append(candidate_dir)

    for directory in dirs_to_scan:
        if not os.path.isdir(directory):
            continue
        for entry in sorted(os.listdir(directory)):
            full_path = os.path.join(directory, entry)
            if os.path.isfile(full_path) and entry.lower().endswith(".json"):
                candidates.append(full_path)

    merged = []
    seen = set()

    for candidate in candidates:
        if not os.path.exists(candidate):
            continue
        try:
            with open(candidate, encoding="utf-8") as fh:
                payload = json.load(fh)
        except (json.JSONDecodeError, OSError):
            continue

        for job in _read_json_records(payload):
            if not isinstance(job, dict):
                continue
            record = dict(job)
            key = record.get("id") or record.get("url") or record.get("title") or "unknown"
            if key in seen:
                continue
            seen.add(key)
            record.setdefault("source", os.path.basename(candidate))
            merged.append(record)

    return merged


def _text(job) -> str:
    title = (job.get("title") or "")
    description = (job.get("description") or job.get("body") or "")
    location = (job.get("location") or "")
    company = (job.get("company") or job.get("company_slug") or "")
    return f"{title} {description} {location} {company}".lower()


def _contains_any(text: str, terms: Iterable[str]) -> bool:
    for term in terms:
        if term.lower() in text:
            return True
    return False


def normalize_job(raw_job: Dict) -> Dict:
    """Generate a normalized job record with metadata and lifecycle fields."""
    title = raw_job.get("title") or "Untitled role"
    company = raw_job.get("company") or raw_job.get("company_name") or "Unknown"
    location = raw_job.get("location") or "Unknown"
    description = raw_job.get("description") or raw_job.get("body") or ""
    source = raw_job.get("source") or "manual"
    text = f"{title} {description} {location}".lower()

    market = "Unknown"
    if any(term in text for term in ["united states", "usa", "us "]):
        market = "United States"
    elif "canada" in text:
        market = "Canada"
    elif any(term in text for term in ["germany", "france", "portugal", "spain", "netherlands", "sweden", "denmark", "norway", "ireland", "uk", "europe", "london", "paris"]):
        market = "Europe"
    elif "brazil" in text or "brasil" in text:
        market = "Brazil"

    tags = []
    for keyword in ["fabric", "azure", "python", "sql", "pyspark", "spark", "power bi", "kql", "etl", "elt", "dbt", "airflow", "lakehouse", "warehouse", "data engineer", "data platform", "analytics engineer"]:
        if keyword in text:
            tags.append(keyword)

    normalized = {
        "id": raw_job.get("id") or raw_job.get("url") or title,
        "title": title,
        "company": company,
        "location": location,
        "market": market,
        "url": raw_job.get("url") or "",
        "source": source,
        "status": raw_job.get("status") or "active",
        "reposted": bool(raw_job.get("reposted")),
        "posted_at": raw_job.get("posted_at") or raw_job.get("date") or "",
        "scraped_at": raw_job.get("scraped_at") or raw_job.get("collected_at") or datetime.now(timezone.utc).date().isoformat(),
        "description": description,
        "tags": sorted(set(tags)),
        "body": description,
        "days_since_first_seen": int(raw_job.get("days_since_first_seen") or 0),
        "last_seen_at": raw_job.get("last_seen_at") or raw_job.get("scraped_at") or datetime.now(timezone.utc).date().isoformat(),
        "is_draft": bool(raw_job.get("is_draft")),
    }
    return normalized


def _posted_date(value) -> date:
    """Parse the date formats used by ATS APIs and imported JSON records."""
    if not value:
        raise ValueError("job has no posted date")
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
        return parsed.date()
    except ValueError:
        return date.fromisoformat(text[:10])


def _source_key(job: Dict) -> str:
    source = str(job.get("source") or job.get("source_name") or "").strip().lower()
    if source in TRUSTED_SOURCES:
        return source
    hostname = urlparse(str(job.get("url") or "")).hostname or ""
    hostname = hostname.lower().removeprefix("www.")
    for trusted in TRUSTED_SOURCES:
        if hostname == trusted or hostname.endswith(f".{trusted}.com") or hostname.endswith(f".{trusted}.app"):
            return trusted
    return source


def is_safe_job(job: Dict, max_age_days: int = MAX_JOB_AGE_DAYS, today: date = None) -> bool:
    """Return whether a job is recent enough and comes from a trusted source."""
    if _source_key(job) not in TRUSTED_SOURCES:
        return False
    try:
        age = (today or datetime.now(timezone.utc).date()) - _posted_date(job.get("posted_at"))
    except ValueError:
        return False
    return 0 <= age.days <= max_age_days


def summarize_lifecycle(job_meta: Dict) -> str:
    """Return a short human-friendly lifecycle summary for a job."""
    days = int(job_meta.get("days_since_first_seen") or 0)
    reposted = bool(job_meta.get("reposted"))
    if reposted:
        return "reposted, still active"
    if days <= 1:
        return "fresh (<=24h), active, not reposted"
    if days <= 3:
        return "fresh (<=3d), active, not reposted"
    if days <= MAX_JOB_AGE_DAYS:
        return "fresh (<=7d), active, not reposted"
    return "aged out or needs review"


def _score(job: Dict) -> Tuple[int, List[str], str]:
    text = _text(job)
    score = 0
    matched = []

    for group_name, terms in PROFILE_KEYWORDS.items():
        if _contains_any(text, terms):
            score += 20
            matched.append(group_name)

    if "data engineer" in text or "data platform" in text or "analytics engineer" in text:
        score += 30
        matched.append("data_engineer_role")
    if "fabric" in text:
        score += 25
        matched.append("fabric")
    if "azure" in text:
        score += 20
        matched.append("azure")
    if "power bi" in text or "powerbi" in text:
        score += 12
        matched.append("powerbi")
    if "sql" in text:
        score += 10
        matched.append("sql")
    if "python" in text:
        score += 10
        matched.append("python")
    if "pyspark" in text or "spark" in text:
        score += 12
        matched.append("spark")
    if "kql" in text or "kusto" in text:
        score += 12
        matched.append("kql")
    if "etl" in text or "elt" in text or "lakehouse" in text or "warehouse" in text:
        score += 15
        matched.append("etl_elt")

    if "remote" in text or "remoto" in text:
        score += 8
    if any(country in text for country in ["united states", "canada", "germany", "france", "netherlands", "portugal", "spain", "sweden", "denmark", "norway", "ireland", "uk", "europe", "london", "paris"]):
        score += 10

    if any(term in text for term in NEGATIVE_KEYWORDS):
        score -= 60

    if "visa" in text and ("sponsorship" in text or "visa support" in text or "relocation" in text):
        score -= 25

    if "citizenship" in text or "us citizen" in text or "eu citizen" in text:
        score -= 40

    return score, matched, text


def match_job(job):
    """Backward compatible wrapper for old tests and simple scoring."""
    if not job:
        return (0, [])
    return _score(job)


def find_jobs(
    jobs: List[Dict],
    query: str = "",
    location: str = "",
    max_results: int = 20,
    safe_search: bool = False,
    max_age_days: int = MAX_JOB_AGE_DAYS,
    brazil_remote: bool = False,
    today: Optional[date] = None,
):
    """Filter and rank jobs for the active user profile."""
    q = (query or "").strip().lower()
    loc = (location or "").strip().lower()
    results = []

    for job in jobs:
        normalized = job if "tags" in job else normalize_job(job)
        text = _text(normalized)

        if safe_search and not is_safe_job(normalized, max_age_days=max_age_days, today=today):
            continue
        if q and q not in text:
            continue
        if loc and loc not in text:
            continue
        if brazil_remote:
            eligible, _ = is_brazil_remote_eligible(normalized)
            if not eligible:
                continue

        if (
            "data engineer" not in text
            and "data platform" not in text
            and "analytics engineer" not in text
            and "fabric" not in text
            and "azure" not in text
            and "etl" not in text
            and "warehouse" not in text
            and "sql" not in text
        ):
            continue

        score, matched, _ = _score(normalized)
        normalized["score"] = score
        normalized["matched"] = matched
        results.append(normalized)

    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:max_results]


def find_jobs_with_fallback(
    jobs: List[Dict],
    query: str = "",
    location: str = "",
    max_results: int = 20,
    safe_search: bool = True,
    max_age_days: Optional[int] = None,
    brazil_remote: bool = False,
    windows: Tuple[int, ...] = FRESHNESS_WINDOWS_DAYS,
    today: Optional[date] = None,
) -> Tuple[List[Dict], int]:
    """Search jobs starting at 24h, expanding progressively across windows if none match."""
    if not safe_search:
        window = max_age_days or MAX_JOB_AGE_DAYS
        results = find_jobs(
            jobs,
            query=query,
            location=location,
            max_results=max_results,
            safe_search=False,
            max_age_days=window,
            brazil_remote=brazil_remote,
            today=today,
        )
        return results, window

    if max_age_days is not None:
        results = find_jobs(
            jobs,
            query=query,
            location=location,
            max_results=max_results,
            safe_search=True,
            max_age_days=max_age_days,
            brazil_remote=brazil_remote,
            today=today,
        )
        return results, max_age_days

    for window in windows:
        results = find_jobs(
            jobs,
            query=query,
            location=location,
            max_results=max_results,
            safe_search=True,
            max_age_days=window,
            brazil_remote=brazil_remote,
            today=today,
        )
        if results:
            return results, window

    return [], windows[-1]


def search_jobs(jobs, query=None, location=None, max_results=20, safe_search=False, max_age_days=MAX_JOB_AGE_DAYS, brazil_remote=False):
    """Backward compatible wrapper around the new finder."""
    if not jobs:
        return []
    normalized = [normalize_job(job) if "tags" not in job else job for job in jobs]
    return find_jobs(
        normalized,
        query=query or "",
        location=location or "",
        max_results=max_results,
        safe_search=safe_search,
        max_age_days=max_age_days,
        brazil_remote=brazil_remote,
    )


def build_resume_prompt(job: Dict) -> str:
    """Build a prompt for an AI to tailor a resume to that job."""
    tags = ", ".join(job.get("tags", [])) or "data engineering"
    return (
        "You are helping tailor a resume for a candidate with the following profile: "
        "Data Engineer, Python, SQL, Microsoft Fabric, Azure, ETL/ELT, Power BI, KQL, and cloud data platforms. "
        f"Target role: {job.get('title', 'Data Engineer')} at {job.get('company', 'the company')}. "
        f"Location: {job.get('location', 'Unknown')}. "
        f"Primary keywords: {tags}. "
        "Write a strong resume summary and a job-specific bullet list focusing on relevant data engineering achievements, Azure/Fabric reuse, SQL/Python, pipeline design, governance, and measurable impact. "
        "Keep the tone professional, concise, and realistic."
    )


def build_job_insights(job: Dict) -> Dict:
    """Return decision-support fields for a ranked job result."""
    score = int(job.get("score") or _score(job)[0])
    matched = list(job.get("matched") or _score(job)[1])
    text = _text(job)

    strengths = []
    for label, terms in (
        ("Data engineering", PROFILE_KEYWORDS["data_engineering"]),
        ("Python and SQL", PROFILE_KEYWORDS["python_sql"]),
        ("Fabric and Azure", PROFILE_KEYWORDS["fabric_azure"]),
        ("Analytics and Power BI", PROFILE_KEYWORDS["analytics"]),
        ("Consulting / enterprise", PROFILE_KEYWORDS["consulting"]),
    ):
        if _contains_any(text, terms):
            strengths.append(label)

    gaps = []
    for label, terms in (
        ("Python", ["python"]),
        ("SQL", ["sql"]),
        ("Cloud data platform", ["azure", "fabric", "databricks", "synapse"]),
        ("Pipelines / ETL", PROFILE_KEYWORDS["data_engineering"]),
    ):
        if not _contains_any(text, terms):
            gaps.append(label)

    blockers = []
    if any(term in text for term in NEGATIVE_KEYWORDS):
        blockers.append("role may be outside the target data-engineering track")
    if "citizenship" in text or "us citizen" in text or "eu citizen" in text:
        blockers.append("citizenship requirement detected")
    if "visa" in text and ("sponsorship" in text or "visa support" in text or "relocation" in text):
        blockers.append("visa or sponsorship restriction detected")

    if score >= 100 and not blockers:
        fit = "strong"
        action = "Apply first; tailor the resume to the highlighted strengths."
    elif score >= 65 and not blockers:
        fit = "promising"
        action = "Review requirements, then apply with a targeted resume."
    elif blockers:
        fit = "caution"
        action = "Confirm eligibility before investing time in an application."
    else:
        fit = "weak"
        action = "Keep as a backup unless the role has an important benefit."

    posted = job.get("posted_at") or ""
    freshness = "date unavailable"
    try:
        age = (datetime.now(timezone.utc).date() - _posted_date(posted)).days
        freshness = "posted today" if age == 0 else f"posted {age} days ago"
    except ValueError:
        pass

    salary_match = re.search(
        r"(?:[$€£]\s?\d[\d,.]*|\d[\d,.]*\s?(?:usd|eur|gbp|brl))",
        str(job.get("description") or job.get("body") or ""),
        flags=re.IGNORECASE,
    )
    is_br_remote, br_reason = is_brazil_remote_eligible(job)
    return {
        "fit": fit,
        "strengths": strengths,
        "gaps": gaps,
        "blockers": blockers,
        "freshness": freshness,
        "salary_signal": salary_match.group(0) if salary_match else "",
        "next_action": action,
        "matched_signals": matched,
        "brazil_remote": is_br_remote,
        "brazil_remote_reason": br_reason,
    }


def save_qualified_jobs(
    jobs: List[Dict],
    path: str = QUALIFIED_DB_PATH,
    minimum_score: int = 65,
) -> int:
    """Persist promising, eligible jobs without duplicating previous searches."""
    qualified = []
    for job in jobs:
        insights = build_job_insights(job)
        if int(job.get("score") or 0) < minimum_score or insights["blockers"]:
            continue
        saved = dict(job)
        saved["insights"] = insights
        saved["saved_at"] = datetime.now(timezone.utc).date().isoformat()
        qualified.append(saved)

    existing = []
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                payload = json.load(fh)
            existing = _read_json_records(payload)
        except (json.JSONDecodeError, OSError):
            existing = []

    merged = {}
    for job in existing + qualified:
        key = job.get("id") or job.get("url") or job.get("title")
        if not key:
            continue
        if key in merged:
            previous = merged[key]
            merged[key] = {**previous, **job, "saved_at": job.get("saved_at", previous.get("saved_at"))}
        else:
            merged[key] = job

    if path:
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
        temporary_path = f"{path}.tmp"
        with open(temporary_path, "w", encoding="utf-8") as fh:
            json.dump(list(merged.values()), fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(temporary_path, path)
    return len(qualified)


def main():
    parser = argparse.ArgumentParser(description="Job finder for Gabriel Carmona's data engineering profile.")
    parser.add_argument("query", nargs="?", default="")
    parser.add_argument("--location", default="")
    parser.add_argument("--market", default="")
    parser.add_argument("--max-results", type=int, default=20)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--reposted", action="store_true")
    parser.add_argument("--max-age-days", type=int, default=None,
                        help="Override freshness limit in days (default: progressive 24h -> 3d -> 7d).")
    parser.add_argument("--unsafe", action="store_true",
                        help="Disable freshness and trusted-source filtering.")
    parser.add_argument("--source-dir", default="", help="Optional folder containing JSON job files to auto-load.")
    parser.add_argument("--json", action="store_true",
                        help="Print ranked jobs and decision-support insights as JSON.")
    parser.add_argument("--no-save", action="store_true",
                        help="Do not save qualified results to qualified_jobs.json.")
    parser.add_argument("--qualified-file", default=QUALIFIED_DB_PATH,
                        help="File where qualified jobs are saved.")
    parser.add_argument("--brazil-remote", "--remote-brazil", "--brazil-only", action="store_true",
                        help="Keep only jobs that accept remote workers based in Brazil.")
    args = parser.parse_args()

    source_dir = args.source_dir or os.path.join(AQUI, "sources")
    jobs = load_jobs(path=DB_PATH, source_dir=source_dir)
    if not jobs:
        print("No jobs found. Put JSON job files in jobs.json or in a sources/ folder and run this again.")
        return

    normalized = [normalize_job(job) for job in jobs]
    filtered = normalized
    if args.draft:
        filtered = [job for job in filtered if job.get("is_draft")]
    if args.reposted:
        filtered = [job for job in filtered if job.get("reposted")]
    if args.market:
        filtered = [job for job in filtered if args.market.lower() in (job.get("market") or "").lower()]

    results, used_window = find_jobs_with_fallback(
        filtered,
        query=args.query or "",
        location=args.location or "",
        max_results=args.max_results,
        safe_search=not args.unsafe,
        max_age_days=args.max_age_days,
        brazil_remote=args.brazil_remote,
    )
    if not results:
        print("No jobs matched your current profile filters.")
        return

    saved_count = 0
    if not args.no_save:
        saved_count = save_qualified_jobs(results, path=args.qualified_file)

    if args.json:
        payload = []
        for item in results:
            enriched = dict(item)
            enriched["insights"] = build_job_insights(item)
            payload.append(enriched)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    print(f"Top {len(results)} matches for Gabriel's data-engineering profile")
    print("=" * 72)
    if not args.unsafe:
        print(f"[*] Freshness window: {format_freshness_window(used_window)}")
    if not args.no_save:
        print(f"Saved {saved_count} qualified job(s) to {args.qualified_file}")
        print()
    for i, item in enumerate(results, 1):
        lifecycle = summarize_lifecycle({
            "days_since_first_seen": item.get("days_since_first_seen", 7),
            "reposted": item.get("reposted", False),
        })
        insights = build_job_insights(item)
        print(
            f"{i}. {item['title']} | {item['company']} | {item['location']}\n"
            f"   fit: {insights['fit']} | score: {item['score']} | "
            f"{insights['freshness']} | tracking: {lifecycle}"
        )
        print(f"   strengths: {', '.join(insights['strengths']) or 'limited profile overlap'}")
        if insights.get("brazil_remote"):
            print(f"   brazil remote: eligible ({insights['brazil_remote_reason']})")
        if insights["gaps"]:
            print(f"   check: {', '.join(insights['gaps'])}")
        if insights["blockers"]:
            print(f"   blockers: {'; '.join(insights['blockers'])}")
        if insights["salary_signal"]:
            print(f"   salary signal: {insights['salary_signal']}")
        print(f"   next: {insights['next_action']}")
        if item.get("url"):
            print(f"   url: {item['url']}")


if __name__ == "__main__":
    main()

