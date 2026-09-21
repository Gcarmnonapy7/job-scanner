import datetime
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from linkedin_scraper import (
    clean_html,
    fetch_linkedin_jobs,
    parse_job_card,
    parse_relative_date,
    satisfies_health_rules,
    save_jobs_to_file,
)

SAMPLE_CARD_HTML = """
<div class="base-card base-search-card base-search-card--link job-search-card" data-entity-urn="urn:li:jobPosting:9988776655">
    <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/9988776655?refId=xyz">
        <span class="sr-only">Senior Data Engineer - Microsoft Fabric</span>
    </a>
    <h3 class="base-search-card__title">Senior Data Engineer - Microsoft Fabric</h3>
    <h4 class="base-search-card__subtitle">
        <a href="https://www.linkedin.com/company/contoso">Contoso Cloud</a>
    </h4>
    <span class="job-search-card__location">São Paulo, Brazil</span>
    <time class="job-search-card__listdate" datetime="2026-09-15">6 days ago</time>
</div>
</li>
"""

SAMPLE_DESCRIPTION = """
We are looking for a Senior Data Engineer with experience in Microsoft Fabric, Azure Data Factory,
Python, and SQL. You will build and optimize our enterprise Lakehouse data pipelines and work with
Power BI analysts. Remote work from Brazil is fully supported.
"""


class LinkedInScraperTests(unittest.TestCase):
    def setUp(self):
        self.today = datetime.date(2026, 9, 21)

    def test_clean_html_removes_tags_and_unescapes(self):
        raw = "<p>Hello&nbsp;<strong>World</strong>!<br>Line 2 &amp; more.</p>"
        cleaned = clean_html(raw)
        self.assertIn("Hello World!", cleaned)
        self.assertIn("Line 2 & more.", cleaned)
        self.assertNotIn("<p>", cleaned)
        self.assertNotIn("&nbsp;", cleaned)

    def test_parse_job_card_extracts_metadata(self):
        job = parse_job_card(SAMPLE_CARD_HTML, today=self.today)
        self.assertIsNotNone(job)
        self.assertEqual(job["id"], "linkedin-9988776655")
        self.assertEqual(job["external_id"], "9988776655")
        self.assertEqual(job["title"], "Senior Data Engineer - Microsoft Fabric")
        self.assertEqual(job["company"], "Contoso Cloud")
        self.assertEqual(job["location"], "São Paulo, Brazil")
        self.assertEqual(job["posted_at"], "2026-09-15")
        self.assertEqual(job["url"], "https://www.linkedin.com/jobs/view/9988776655")

    def test_health_rules_freshness(self):
        job_recent = {
            "title": "Data Engineer",
            "posted_at": "2026-09-15",
            "location": "Brazil",
        }
        passed, reason = satisfies_health_rules(job_recent, SAMPLE_DESCRIPTION, max_age_days=14, today=self.today)
        self.assertTrue(passed, msg=reason)

        job_stale = {
            "title": "Data Engineer",
            "posted_at": "2026-08-01",  # > 14 days ago
            "location": "Brazil",
        }
        passed_stale, reason_stale = satisfies_health_rules(job_stale, SAMPLE_DESCRIPTION, max_age_days=14, today=self.today)
        self.assertFalse(passed_stale)
        self.assertIn("Aged out", reason_stale)

    def test_health_rules_rejects_negative_keywords(self):
        job_fe = {
            "title": "Frontend React Developer",
            "posted_at": "2026-09-18",
            "location": "Brazil",
        }
        passed, reason = satisfies_health_rules(job_fe, SAMPLE_DESCRIPTION, max_age_days=14, today=self.today)
        self.assertFalse(passed)
        self.assertIn("negative keyword", reason.lower())

        job_sales = {
            "title": "Pre-Sales Engineer / Solutions Architect",
            "posted_at": "2026-09-18",
            "location": "Brazil",
        }
        passed_sales, reason_sales = satisfies_health_rules(job_sales, SAMPLE_DESCRIPTION, max_age_days=14, today=self.today)
        self.assertFalse(passed_sales)
        self.assertIn("negative keyword", reason_sales.lower())

    def test_health_rules_rejects_hard_blockers(self):
        job_clearance = {
            "title": "Azure Data Platform Engineer",
            "posted_at": "2026-09-18",
            "location": "Remote",
        }
        desc_with_blocker = SAMPLE_DESCRIPTION + "\nRequirements: Must have an active security clearance and be a US citizen only."
        passed, reason = satisfies_health_rules(job_clearance, desc_with_blocker, max_age_days=14, today=self.today)
        self.assertFalse(passed)
        self.assertIn("blocker", reason.lower())

    def test_health_rules_rejects_empty_description(self):
        job = {
            "title": "Azure Data Engineer",
            "posted_at": "2026-09-18",
            "location": "Remote",
        }
        passed, reason = satisfies_health_rules(job, "Short desc", max_age_days=14, today=self.today)
        self.assertFalse(passed)
        self.assertIn("too brief", reason.lower())

    def test_save_jobs_to_file_idempotency(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            file_path = os.path.join(tmpdir, "test_jobs.json")
            test_job = {
                "id": "linkedin-111",
                "title": "Data Engineer",
                "company": "Avanade",
                "posted_at": "2026-09-19",
                "source": "linkedin",
            }
            added_first = save_jobs_to_file([test_job], path=file_path)
            self.assertEqual(added_first, 1)

            # Re-saving same job should not duplicate
            added_second = save_jobs_to_file([test_job], path=file_path)
            self.assertEqual(added_second, 0)

            with open(file_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertEqual(len(data), 1)


if __name__ == "__main__":
    unittest.main()

