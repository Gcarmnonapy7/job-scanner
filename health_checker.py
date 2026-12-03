#!/usr/bin/env python3
"""Job Health and Quality Assessment Engine for vagas-scanner.

Audits and scores job opportunities based on:
1. Freshness (0-25 pts): Progressive 24h -> 3 days -> 7 days max window (<=1d 25 pts, <=3d 20 pts, <=7d 15 pts, >7d stale).
2. Role & Stack Fit (0-30 pts): Data Engineering, Microsoft Fabric, Azure, PySpark, SQL, ETL/ELT.
3. Content & Transparency (0-25 pts): Description depth, responsibilities, scam & ghost-job checks.
4. Work Eligibility & Legitimacy (0-20 pts): Remote viability, visa sponsorship, legal blockers.

Produces a standardized 0-100 Health Score, letter grade, and itemized blockers/warnings.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

from search_jobs import (
    DEFAULT_FRESHNESS_DAYS,
    FRESHNESS_WINDOWS_DAYS,
    MAX_JOB_AGE_DAYS,
    NEGATIVE_KEYWORDS,
    PROFILE_KEYWORDS,
    _posted_date,
    format_freshness_window,
    normalize_job,
)

try:
    from remote_filter import is_brazil_remote_eligible
except ImportError:
    from search_jobs import is_brazil_remote_eligible

# Hard legal & eligibility blockers for international hiring from Brazil
HARD_BLOCKERS = [
    "security clearance",
    "must be a us citizen",
    "u.s. citizen only",
    "us citizens only",
    "us citizenship required",
    "must be a u.s. citizen",
    "must be an eu citizen",
    "eu citizens only",
    "canadian citizen only",
    "canadian citizens only",
    "active secret clearance",
    "active top secret clearance",
    "ts/sci",
    "polygraph required",
    "no visa sponsorship",
    "unable to sponsor",
    "not sponsoring",
    "will not sponsor",
    "cannot sponsor",
    "not able to provide sponsorship",
    "no c2c",
]

# Ghost job & scam warning patterns
SCAM_INDICATORS = [
    "wire transfer",
    "pay application fee",
    "cryptocurrency wallet",
    "send money for equipment",
    "interview via telegram",
    "confidential client payment",
    "deposit check",
]

GHOST_JOB_PATTERNS = [
    r"join our talent (?:pool|community)",
    r"general application",
    r"future opportunities",
    r"express interest in future",
    r"resume bank",
]

# Positive stack keywords for Data Engineering / Azure / Fabric
CORE_STACK_KEYWORDS = {
    "fabric": 5,
    "microsoft fabric": 6,
    "azure": 4,
    "pyspark": 4,
    "spark": 3,
    "python": 3,
    "sql": 3,
    "databricks": 4,
    "data factory": 4,
    "synapse": 4,
    "power bi": 3,
    "powerbi": 3,
    "lakehouse": 4,
    "etl": 3,
    "elt": 3,
    "dbt": 3,
    "airflow": 3,
    "data engineer": 4,
    "data platform": 4,
    "analytics engineer": 3,
}


@dataclass
class HealthReport:
    """Detailed health and safety assessment of a job opportunity."""
    is_healthy: bool
    score: int  # 0 to 100
    grade: str  # A+, A, B, C, F
    age_days: Optional[int]
    breakdown: Dict[str, int] = field(default_factory=dict)
    blockers: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    highlights: List[str] = field(default_factory=list)
    summary: str = ""
    is_brazil_remote: bool = False
    brazil_remote_reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def calculate_freshness_score(
    posted_at_raw: Any,
    max_age_days: int = MAX_JOB_AGE_DAYS,
    today: Optional[date] = None,
) -> Tuple[int, Optional[int], List[str], List[str], List[str]]:
    """Evaluate posting date freshness.
    Returns: (score [0-25], age_days, blockers, warnings, highlights)
    """
    today = today or datetime.now(timezone.utc).date()
    blockers: List[str] = []
    warnings: List[str] = []
    highlights: List[str] = []

    if not posted_at_raw:
        return 0, None, ["Missing posted date (cannot verify freshness)"], [], []

    try:
        job_date = _posted_date(posted_at_raw)
        age = (today - job_date).days
    except Exception:
        return 0, None, ["Unparseable posted_at date"], [], []

    if age < 0:
        return 0, age, ["Invalid future posting date"], [], []

    if age > max_age_days:
        return 0, age, [f"Aged out ({age} days old > {max_age_days} day limit)"], [], []

    # Freshness points tiered within the window (24h -> 3d -> 7d)
    if age <= 1:
        points = 25
        highlights.append(f"Ultra-fresh posting (last 24h / {age} day{'s' if age != 1 else ''} ago)")
    elif age <= 3:
        points = 20
        highlights.append(f"Fresh posting ({age} days ago, <=3d window)")
    elif age <= 7:
        points = 15
        warnings.append(f"Posting is {age} days old (7-day fallback window)")
    else:
        points = 10
        warnings.append(f"Posting is {age} days old (approaching {max_age_days}-day cutoff)")

    return points, age, blockers, warnings, highlights


def calculate_content_quality(
    description: str,
    title: str = "",
) -> Tuple[int, List[str], List[str], List[str]]:
    """Evaluate description substance, structure, and scam/ghost flags.
    Returns: (score [0-25], blockers, warnings, highlights)
    """
    blockers: List[str] = []
    warnings: List[str] = []
    highlights: List[str] = []

    clean_desc = (description or "").strip()
    desc_len = len(clean_desc)
    desc_lower = clean_desc.lower()

    # 1. Length check
    if desc_len < 100:
        return 0, ["Description too brief or unavailable (< 100 characters)"], [], []

    # 2. Scam indicators (instant disqualification)
    for scam in SCAM_INDICATORS:
        if scam in desc_lower:
            return 0, [f"Scam indicator detected: '{scam}'"], [], []

    # 3. Ghost job / talent pool indicator
    for pattern in GHOST_JOB_PATTERNS:
        if re.search(pattern, desc_lower):
            warnings.append("Possible ghost job or general talent pool notice")
            break

    # Length scoring
    if desc_len >= 1500:
        points = 15
        highlights.append("Comprehensive, high-detail job description")
    elif desc_len >= 750:
        points = 12
    elif desc_len >= 350:
        points = 8
    else:
        points = 4
        warnings.append("Relatively short job description (less than 350 chars)")

    # Structural richness (mentions responsibilities, requirements, qualifications, benefits)
    has_responsibilities = bool(re.search(r"\b(responsibilit\w*|duties|what you(?:'ll| will) do|atividades)\b", desc_lower))
    has_requirements = bool(re.search(r"\b(requirement\w*|qualificat\w*|what you need|skills|requisitos|experi[êe]ncia)\b", desc_lower))
    has_benefits = bool(re.search(r"\b(benefit\w*|perks|compensation|remunera\w*|sal[áa]rio\w*|benef[íi]cios)\b", desc_lower))

    structure_bonus = 0
    if has_responsibilities and has_requirements:
        structure_bonus += 6
        highlights.append("Well-structured posting with distinct responsibilities and requirements")
    elif has_responsibilities or has_requirements:
        structure_bonus += 3

    if has_benefits:
        structure_bonus += 4
        highlights.append("Includes compensation or benefits transparency")

    total_content_points = min(25, points + structure_bonus)
    return total_content_points, blockers, warnings, highlights


def calculate_stack_fit(
    title: str,
    description: str,
) -> Tuple[int, List[str], List[str], List[str]]:
    """Evaluate role alignment and tech stack match for Data Engineering.
    Returns: (score [0-30], blockers, warnings, highlights)
    """
    blockers: List[str] = []
    warnings: List[str] = []
    highlights: List[str] = []

    title_lower = (title or "").lower()
    desc_lower = (description or "").lower()
    full_text = f"{title_lower} {desc_lower}"

    # 1. Negative role keywords in title
    for neg in NEGATIVE_KEYWORDS:
        pattern = rf"\b{re.escape(neg)}\b"
        if re.search(pattern, title_lower):
            return 0, [f"Title contains negative keyword: '{neg}'"], [], []

    # 2. Data role verification
    is_data_title = bool(re.search(r"\b(data|analytics|bi|fabric|azure|etl|warehouse|lakehouse)\b", title_lower))
    title_points = 6 if is_data_title else 0
    if is_data_title:
        highlights.append(f"Target data engineering title: '{title}'")
    else:
        warnings.append("Job title does not explicitly mention data/analytics")

    # 3. Stack points accumulation
    found_tech = []
    stack_score = 0
    for kw, weight in CORE_STACK_KEYWORDS.items():
        pattern = rf"\b{re.escape(kw)}\b"
        if re.search(pattern, full_text):
            found_tech.append(kw)
            stack_score += weight

    stack_points = min(24, stack_score)
    if any(k in found_tech for k in ["fabric", "microsoft fabric"]):
        highlights.append("High-priority Microsoft Fabric opportunity")
    if any(k in found_tech for k in ["azure", "databricks", "data factory"]):
        highlights.append("Azure Data Platform stack match")

    total_fit_score = min(30, title_points + stack_points)
    if total_fit_score < 10:
        warnings.append("Low tech stack keyword density for data platform")

    return total_fit_score, blockers, warnings, highlights


def calculate_eligibility_score(
    description: str,
    location: str = "",
    market: str = "",
) -> Tuple[int, List[str], List[str], List[str]]:
    """Screen for legal blockers, citizenship limits, and remote/international suitability.
    Returns: (score [0-20], blockers, warnings, highlights)
    """
    blockers: List[str] = []
    warnings: List[str] = []
    highlights: List[str] = []

    desc_lower = (description or "").lower()
    loc_lower = (location or "").lower()
    full_text = f"{loc_lower} {desc_lower}"

    # 1. Hard blocker checks
    for blocker in HARD_BLOCKERS:
        if blocker in desc_lower:
            return 0, [f"Description contains hard blocker: '{blocker}'"], [], []

    # 2. Remote / International eligibility bonuses and Brazil remote check
    points = 10  # Baseline for compliant posting
    is_br, br_reason = is_brazil_remote_eligible({
        "title": "",
        "location": location,
        "description": description,
        "market": market,
    })
    if is_br:
        points += 6
        highlights.append("Remote friendly or LatAm/Brazil eligible")
        highlights.append(f"Accepts Brazilian remote candidates ({br_reason})")
    elif re.search(r"\b(remote|remoto|work from anywhere|anywhere in the world|global|latin america|latam)\b", full_text):
        points += 4
        highlights.append("Remote friendly or LatAm eligible")

    if re.search(r"\b(visa sponsorship|relocation assistance|will sponsor|sponsorship available)\b", desc_lower):
        points += 4
        highlights.append("Explicit visa sponsorship or relocation assistance offered")

    # 3. Restrictive local warnings (not hard blockers, but flags)
    if re.search(r"\b(must reside in|hybrid|in-office \d+ days|must be located in)\b", full_text):
        if not re.search(r"\b(brazil|brasil|s[ãa]o paulo)\b", loc_lower):
            warnings.append(f"Potential location constraint: '{location or 'see description'}'")

    return min(20, points), blockers, warnings, highlights


def assess_job_health(
    job: Dict,
    description: Optional[str] = None,
    max_age_days: int = MAX_JOB_AGE_DAYS,
    today: Optional[date] = None,
) -> HealthReport:
    """Comprehensive health assessment of a job candidate.

    Args:
        job: Job dictionary (must contain at least title, and ideally posted_at, location)
        description: Full text description. If omitted, uses job['description'] or job['body']
        max_age_days: Cutoff for fresh jobs (default 7 days)
        today: Reference date for freshness calculations (defaults to UTC today)

    Returns:
        HealthReport with total score (0-100), grade, breakdown, blockers, and recommendations.
    """
    today = today or datetime.now(timezone.utc).date()
    desc = description if description is not None else (job.get("description") or job.get("body") or "")
    title = job.get("title") or ""
    location = job.get("location") or ""
    market = job.get("market") or ""

    all_blockers: List[str] = []
    all_warnings: List[str] = []
    all_highlights: List[str] = []

    # Check Brazil remote eligibility specifically
    is_br_remote, br_reason = is_brazil_remote_eligible(
        job if description is None else {**job, "description": description}
    )

    # 1. Freshness
    fresh_pts, age_days, f_blockers, f_warn, f_high = calculate_freshness_score(
        job.get("posted_at"), max_age_days=max_age_days, today=today
    )
    all_blockers.extend(f_blockers)
    all_warnings.extend(f_warn)
    all_highlights.extend(f_high)

    # 2. Content Quality
    content_pts, c_blockers, c_warn, c_high = calculate_content_quality(desc, title=title)
    all_blockers.extend(c_blockers)
    all_warnings.extend(c_warn)
    all_highlights.extend(c_high)

    # 3. Stack Fit
    fit_pts, s_blockers, s_warn, s_high = calculate_stack_fit(title, desc)
    all_blockers.extend(s_blockers)
    all_warnings.extend(s_warn)
    all_highlights.extend(s_high)

    # 4. Eligibility
    elig_pts, e_blockers, e_warn, e_high = calculate_eligibility_score(desc, location=location, market=market)
    all_blockers.extend(e_blockers)
    all_warnings.extend(e_warn)
    all_highlights.extend(e_high)

    breakdown = {
        "freshness": fresh_pts,
        "content_quality": content_pts,
        "stack_fit": fit_pts,
        "eligibility": elig_pts,
    }

    # If any hard blocker exists, the job fails health check and score is heavily penalized
    if all_blockers:
        total_score = min(35, fresh_pts + content_pts + fit_pts + elig_pts)
        is_healthy = False
        grade = "F"
        summary = f"REJECTED: {all_blockers[0]}"
    else:
        total_score = fresh_pts + content_pts + fit_pts + elig_pts
        is_healthy = total_score >= 60

        if total_score >= 88:
            grade = "A+"
        elif total_score >= 75:
            grade = "A"
        elif total_score >= 60:
            grade = "B"
        elif total_score >= 45:
            grade = "C"
        else:
            grade = "F"

        if is_healthy:
            summary = f"HEALTHY ({grade}, {total_score}/100) — {len(all_highlights)} positive indicators"
        else:
            summary = f"MARGINAL ({grade}, {total_score}/100) — Low overall score or missing criteria"

    return HealthReport(
        is_healthy=is_healthy,
        score=total_score,
        grade=grade,
        age_days=age_days,
        breakdown=breakdown,
        blockers=all_blockers,
        warnings=all_warnings,
        highlights=all_highlights,
        summary=summary,
        is_brazil_remote=is_br_remote,
        brazil_remote_reason=br_reason,
    )


def _run_audit(
    jobs: List[Any],
    file_path: str,
    min_score: int,
    limit: Optional[int],
    brazil_remote_only: bool,
    window_days: int,
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """Run a single health audit pass for a given freshness window in days."""
    total_scanned = 0
    healthy_count = 0
    blocked_count = 0
    grades: Dict[str, int] = {"A+": 0, "A": 0, "B": 0, "C": 0, "F": 0}
    scored_jobs = []

    for item in jobs:
        if not isinstance(item, dict):
            continue
        report = assess_job_health(item, max_age_days=window_days, today=today)
        if brazil_remote_only and not report.is_brazil_remote:
            continue

        total_scanned += 1
        grades[report.grade] = grades.get(report.grade, 0) + 1

        if report.is_healthy and report.score >= min_score:
            healthy_count += 1
        if report.blockers:
            blocked_count += 1

        scored_jobs.append({
            "id": item.get("id") or item.get("url"),
            "title": item.get("title"),
            "company": item.get("company"),
            "location": item.get("location"),
            "score": report.score,
            "grade": report.grade,
            "is_healthy": report.is_healthy,
            "age_days": report.age_days,
            "summary": report.summary,
            "highlights": report.highlights,
            "warnings": report.warnings,
            "blockers": report.blockers,
            "brazil_remote": report.is_brazil_remote,
            "brazil_remote_reason": report.brazil_remote_reason,
        })

    # Sort descending by health score
    scored_jobs.sort(key=lambda x: x["score"], reverse=True)

    if limit:
        scored_jobs = scored_jobs[:limit]

    return {
        "file": file_path,
        "freshness_window_days": window_days,
        "total_scanned": total_scanned,
        "healthy_count": healthy_count,
        "healthy_percentage": round((healthy_count / total_scanned * 100), 1) if total_scanned else 0,
        "blocked_count": blocked_count,
        "grades": grades,
        "results": scored_jobs,
    }


def audit_job_database(
    file_path: str,
    min_score: int = 60,
    limit: Optional[int] = None,
    brazil_remote_only: bool = False,
    max_age_days: Optional[int] = None,
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """Audit all jobs in a JSON database file using progressive 24h -> 3d -> 7d windows."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Database not found: {file_path}")

    with open(file_path, "r", encoding="utf-8") as fh:
        raw_data = json.load(fh)

    if isinstance(raw_data, list):
        jobs = raw_data
    elif isinstance(raw_data, dict):
        jobs = raw_data.get("jobs") or list(raw_data.values())
    else:
        jobs = []

    if max_age_days is not None:
        return _run_audit(jobs, file_path, min_score, limit, brazil_remote_only, max_age_days, today=today)

    last_audit: Dict[str, Any] = {}
    for window in FRESHNESS_WINDOWS_DAYS:
        audit = _run_audit(jobs, file_path, min_score, limit, brazil_remote_only, window, today=today)
        last_audit = audit
        if audit["healthy_count"] > 0:
            return audit

    return last_audit


def clean_unhealthy_jobs(
    file_path: str,
    remove_grades: Tuple[str, ...] = ("F",),
    backup: bool = True,
    max_age_days: int = MAX_JOB_AGE_DAYS,
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """Remove unhealthy jobs matching specified grades from a database file.

    Args:
        file_path: Path to jobs JSON database.
        remove_grades: Tuple of letter grades to remove (e.g. ("F",)).
        backup: If True, writes a copy to <file_path>.bak before updating.
        today: Optional reference date for freshness scoring.

    Returns:
        Summary dict containing counts and status.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Database not found: {file_path}")

    with open(file_path, "r", encoding="utf-8") as fh:
        raw_data = json.load(fh)

    target_grades = {g.strip().upper() for g in remove_grades}

    removed_jobs: List[Dict[str, Any]] = []
    backup_file = None

    if isinstance(raw_data, list):
        kept_records = []
        for item in raw_data:
            if not isinstance(item, dict):
                kept_records.append(item)
                continue
            report = assess_job_health(item, max_age_days=max_age_days, today=today)
            if report.grade.upper() in target_grades:
                removed_jobs.append({
                    "id": item.get("id") or item.get("url") or item.get("title"),
                    "title": item.get("title"),
                    "company": item.get("company"),
                    "grade": report.grade,
                    "score": report.score,
                    "reason": report.summary,
                })
            else:
                kept_records.append(item)
        new_data = kept_records

    elif isinstance(raw_data, dict):
        if isinstance(raw_data.get("jobs"), list):
            kept_jobs = []
            for item in raw_data["jobs"]:
                if not isinstance(item, dict):
                    kept_jobs.append(item)
                    continue
                report = assess_job_health(item, max_age_days=max_age_days, today=today)
                if report.grade.upper() in target_grades:
                    removed_jobs.append({
                        "id": item.get("id") or item.get("url") or item.get("title"),
                        "title": item.get("title"),
                        "company": item.get("company"),
                        "grade": report.grade,
                        "score": report.score,
                        "reason": report.summary,
                    })
                else:
                    kept_jobs.append(item)
            new_data = dict(raw_data)
            new_data["jobs"] = kept_jobs
        else:
            # Keyed by job_id/url
            new_dict = {}
            for k, item in raw_data.items():
                if not isinstance(item, dict):
                    new_dict[k] = item
                    continue
                report = assess_job_health(item, max_age_days=max_age_days, today=today)
                if report.grade.upper() in target_grades:
                    removed_jobs.append({
                        "id": k,
                        "title": item.get("title"),
                        "company": item.get("company"),
                        "grade": report.grade,
                        "score": report.score,
                        "reason": report.summary,
                    })
                else:
                    new_dict[k] = item
            new_data = new_dict
    else:
        new_data = raw_data

    # If any jobs were removed, write backup and save new file
    if removed_jobs:
        if backup:
            backup_file = f"{file_path}.bak"
            import shutil
            shutil.copy2(file_path, backup_file)

        with open(file_path, "w", encoding="utf-8") as fh:
            json.dump(new_data, fh, ensure_ascii=False, indent=2)

    total_scanned = len(removed_jobs) + (
        len(new_data) if isinstance(new_data, list) else len(new_data.get("jobs", [])) if "jobs" in new_data else len(new_data)
    )

    return {
        "file": file_path,
        "backup_file": backup_file,
        "total_scanned": total_scanned,
        "removed_count": len(removed_jobs),
        "kept_count": total_scanned - len(removed_jobs),
        "removed_jobs": removed_jobs,
        "removed_grades": list(target_grades),
    }


def main():
    parser = argparse.ArgumentParser(description="Audit and assess job health and quality.")
    parser.add_argument("--file", default="qualified_jobs.json", help="Path to jobs JSON database")
    parser.add_argument("--min-score", type=int, default=60, help="Minimum health score threshold (default: 60)")
    parser.add_argument("--limit", type=int, default=15, help="Number of jobs to display in report")
    parser.add_argument("--max-age-days", type=int, default=None,
                        help="Override freshness window in days (default: progressive 24h -> 3d -> 7d; purge defaults to 7d)")
    parser.add_argument("--purge-f", "--remove-f", action="store_true", help="Remove all F-tier jobs from the database")
    parser.add_argument("--remove-grades", default="F", help="Comma-separated grades to remove when purging (default: 'F')")
    parser.add_argument("--brazil-remote", "--remote-brazil", "--brazil-only", action="store_true",
                        help="Filter audit for jobs that accept Brazilian remote employees")
    parser.add_argument("--no-backup", action="store_true", help="Do not create a .bak backup file when removing jobs")
    parser.add_argument("-y", "--yes", action="store_true", help="Automatically confirm removal without interactive prompt")
    parser.add_argument("--json", action="store_true", help="Output full report as JSON")
    args = parser.parse_args()

    target_file = os.path.join(AQUI, args.file) if not os.path.isabs(args.file) else args.file
    if not os.path.exists(target_file):
        print(f"[-] File not found: {target_file}")
        sys.exit(1)

    purge_max_age = args.max_age_days if args.max_age_days is not None else MAX_JOB_AGE_DAYS

    # Direct purge request
    if args.purge_f:
        grades_to_remove = tuple(g.strip().upper() for g in args.remove_grades.split(","))
        res = clean_unhealthy_jobs(
            target_file,
            remove_grades=grades_to_remove,
            backup=not args.no_backup,
            max_age_days=purge_max_age,
        )
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(f"[*] Cleaning database: {target_file}")
            print(f"[OK] Purged {res['removed_count']} unhealthy jobs (grades: {', '.join(res['removed_grades'])}).")
            print(f"     Remaining jobs: {res['kept_count']}.")
            if res['backup_file']:
                print(f"     Backup saved to: {res['backup_file']}")
        return

    filter_desc = " [Filter: Brazilian Remote Eligible]" if args.brazil_remote else ""
    print(f"[*] Auditing Job Health in: {target_file}{filter_desc}")
    audit = audit_job_database(
        target_file,
        min_score=args.min_score,
        limit=args.limit,
        brazil_remote_only=args.brazil_remote,
        max_age_days=args.max_age_days,
    )

    if args.json:
        print(json.dumps(audit, indent=2, ensure_ascii=False))
        return

    print("\n" + "=" * 65)
    print("   JOB HEALTH AUDIT SUMMARY")
    print("=" * 65)
    print(f"Freshness Window: {format_freshness_window(audit['freshness_window_days'])}")
    print(f"Total Jobs Analyzed: {audit['total_scanned']}")
    print(f"Healthy Opportunities: {audit['healthy_count']} ({audit['healthy_percentage']}%)")
    print(f"Disqualified / Blocked: {audit['blocked_count']}")
    print(f"Grade Breakdown: A+: {audit['grades']['A+']} | A: {audit['grades']['A']} | B: {audit['grades']['B']} | C: {audit['grades']['C']} | F: {audit['grades']['F']}")
    print("-" * 65)
    print(f"Top {len(audit['results'])} Highest-Health Opportunities:")
    print("-" * 65)

    for i, j in enumerate(audit['results'], 1):
        status_symbol = "[OK]" if j["is_healthy"] else "[X]"
        print(f"[{i:02d}] {status_symbol} [{j['grade']} | {j['score']}/100] {j['title']} @ {j['company']}")
        print(f"     Location: {j['location']} | Age: {j['age_days'] or '?'} days")
        if j.get("brazil_remote"):
            print(f"     Brazil Remote: Eligible ({j.get('brazil_remote_reason')})")
        if j['highlights']:
            print(f"     Highlights: {', '.join(j['highlights'][:2])}")
        if j['blockers']:
            print(f"     Blockers: {', '.join(j['blockers'])}")
        print()

    # If F-tier jobs are detected, offer to remove them interactively
    f_count = audit['grades'].get('F', 0)
    if f_count > 0:
        if args.yes:
            res = clean_unhealthy_jobs(target_file, remove_grades=("F",), backup=not args.no_backup, max_age_days=purge_max_age)
            print(f"[OK] Automatically purged {res['removed_count']} F-tier jobs.")
            print(f"     Remaining jobs in {os.path.basename(target_file)}: {res['kept_count']}.")
            if res['backup_file']:
                print(f"     Backup saved to: {res['backup_file']}")
        elif sys.stdin.isatty():
            try:
                prompt_text = f"\nFound {f_count} F-tier jobs in {os.path.basename(target_file)}. Remove them now? (y/N): "
                choice = input(prompt_text).strip().lower()
                if choice == "y":
                    res = clean_unhealthy_jobs(target_file, remove_grades=("F",), backup=not args.no_backup, max_age_days=purge_max_age)
                    print(f"[OK] Successfully purged {res['removed_count']} F-tier jobs.")
                    print(f"     Remaining jobs: {res['kept_count']}.")
                    if res['backup_file']:
                        print(f"     Backup saved to: {res['backup_file']}")
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == "__main__":
    main()
