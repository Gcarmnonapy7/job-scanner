"""Remote eligibility and location screening for Brazilian employees.

Evaluates job postings against Brazil remote eligibility:
- Direct Brazil remote (Remote - Brazil, São Paulo, Rio, etc.)
- LatAm / Latin America / Americas remote
- Worldwide / Global remote / Work from anywhere
- International contractor / EOR arrangements (Deel, Remote.com, Oyster, PJ, CLT)
- Strict disqualification of US/Canada/UK/EU-only and security clearance restrictions.
"""

import re
from typing import Dict, Tuple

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
    """Determine whether a job opportunity accepts remote workers based in Brazil.

    Evaluates:
      1. Hard disqualifiers (e.g. US/Canada/UK/EU-only restrictions, strict foreign residency).
      2. Remote feasibility (remoto flag or remote/work-from-home keywords).
      3. Positive geographic eligibility (Direct Brazil remote, LatAm/Americas, Worldwide/Global, or contractor platforms).

    Returns:
      (is_eligible: bool, reason: str)
    """
    title = str(job.get("title") or "").lower()
    location = str(job.get("location") or "").lower()
    description = str(job.get("description") or job.get("body") or "").lower()
    full_text = f"{title} {location} {description}"

    # 1. Check disqualifiers
    for pattern in BRAZIL_REMOTE_DISQUALIFIERS:
        if re.search(pattern, full_text):
            return False, f"Disqualified: '{pattern}'"

    # 2. Check remote indicator
    is_remote = (
        bool(job.get("remoto"))
        or bool(job.get("remote"))
        or str(job.get("workplace_type") or "").lower() in ("remote", "telecommute")
        or bool(re.search(r"\b(remote|remoto|work from anywhere|anywhere in the world|work from home|telecommute|home office)\b", full_text))
    )
    if not is_remote:
        # Check if local São Paulo / Brazil on-site/hybrid
        if re.search(r"\b(brazil|brasil|s[ãa]o paulo)\b", location):
            return True, "Local Brazil / São Paulo position"
        return False, "Not a remote or Brazil-based role"

    # 3. Check positive geographic alignment
    if re.search(r"\b(brazil|brasil|s[ãa]o paulo|rio de janeiro|curitiba|belo horizonte|porto alegre|florian[óo]polis|recife|salvador|campinas)\b", location) or re.search(r"\b(brazil|brasil)\b", title):
        return True, "Direct Brazil remote"

    if re.search(r"\b(latam|latin america|am[ée]rica latina|south america|am[ée]rica do sul|americas|remote - americas|western hemisphere)\b", full_text):
        return True, "Latin America / Americas remote"

    if re.search(r"\b(work from anywhere|anywhere in the world|global remote|remote worldwide|worldwide remote|remote (?:anywhere|globally)|any location|all locations|worldwide)\b", full_text):
        return True, "Worldwide / Global remote"

    if re.search(r"\b(hires? (?:from|in) brazil|brazilian (?:candidates?|engineers?)|contractor (?:in|from) brazil|via deel|via remote\.com|via oyster|contrato pj|clt)\b", full_text):
        return True, "Brazil-compatible international contractor/employment"

    return False, "Remote, but lacks explicit Brazil/LatAm/Global eligibility"
