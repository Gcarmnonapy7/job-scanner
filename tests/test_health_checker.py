#!/usr/bin/env python3
import os
import sys
import unittest
from datetime import date

AQUI = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(AQUI)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from health_checker import (
    assess_job_health,
    audit_job_database,
    calculate_content_quality,
    calculate_eligibility_score,
    calculate_freshness_score,
    calculate_stack_fit,
)

SAMPLE_HEALTHY_DESC = """
About the Role:
We are looking for a Senior Data Engineer specializing in Microsoft Fabric and Azure Data Platform to join our global team.
This position is 100% remote and open to candidates across the Americas, including Brazil.

Responsibilities:
- Build, optimize, and maintain end-to-end data pipelines using Microsoft Fabric, Azure Data Factory, and PySpark.
- Design Lakehouse architectures using Delta Lake and SQL.
- Implement data governance and monitor data quality.

Qualifications & Requirements:
- 3+ years of experience with Python, SQL, and PySpark.
- Deep expertise with Microsoft Fabric (Lakehouse, DirectLake) and Azure Synapse / ADF.
- Experience with Power BI data modeling and CI/CD for analytics.
- Fluent English communication.

Benefits:
- Competitive compensation in USD ($5,000 - $7,000 / month).
- Remote work stipend, health insurance, and flexible PTO.
"""


class TestHealthChecker(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 9, 28)

    def test_freshness_scoring(self):
        # 1 day old (<=24h prime)
        score, age, blockers, warnings, highlights = calculate_freshness_score("2026-09-27", today=self.today)
        self.assertEqual(score, 25)
        self.assertEqual(age, 1)
        self.assertEqual(len(blockers), 0)
        self.assertTrue(any("24h" in h.lower() or "fresh" in h.lower() for h in highlights))

        # 3 days old (<=3d window)
        score_3, age_3, blockers_3, _, _ = calculate_freshness_score("2026-09-25", today=self.today)
        self.assertEqual(score_3, 20)
        self.assertEqual(age_3, 3)
        self.assertEqual(len(blockers_3), 0)

        # 6 days old (<=7d fallback window)
        score_6, age_6, blockers_6, _, _ = calculate_freshness_score("2026-09-22", today=self.today)
        self.assertEqual(score_6, 15)
        self.assertEqual(age_6, 6)
        self.assertEqual(len(blockers_6), 0)

        # 8 days old (>7 days cutoff)
        score_old, age_old, blockers_old, _, _ = calculate_freshness_score("2026-09-20", today=self.today)
        self.assertEqual(score_old, 0)
        self.assertEqual(age_old, 8)
        self.assertTrue(any("aged out" in b.lower() for b in blockers_old))

        # Missing date
        score_none, _, blockers_none, _, _ = calculate_freshness_score(None, today=self.today)
        self.assertEqual(score_none, 0)
        self.assertTrue(len(blockers_none) > 0)

    def test_content_quality_detection(self):
        # High quality posting
        score, blockers, warnings, highlights = calculate_content_quality(SAMPLE_HEALTHY_DESC, title="Data Engineer")
        self.assertGreaterEqual(score, 20)
        self.assertEqual(len(blockers), 0)
        self.assertTrue(any("structured" in h.lower() for h in highlights))

        # Short / scrap content
        short_score, short_blockers, _, _ = calculate_content_quality("Join us!", title="Data Engineer")
        self.assertEqual(short_score, 0)
        self.assertTrue(any("too brief" in b.lower() for b in short_blockers))

        # Scam pattern
        scam_desc = SAMPLE_HEALTHY_DESC + "\nPlease send a wire transfer or pay application fee for equipment processing."
        scam_score, scam_blockers, _, _ = calculate_content_quality(scam_desc, title="Data Engineer")
        self.assertEqual(scam_score, 0)
        self.assertTrue(any("scam" in b.lower() for b in scam_blockers))

    def test_stack_fit_and_negative_keywords(self):
        # Good stack match
        score, blockers, warnings, highlights = calculate_stack_fit("Senior Data Engineer", SAMPLE_HEALTHY_DESC)
        self.assertGreaterEqual(score, 25)
        self.assertEqual(len(blockers), 0)
        self.assertTrue(any("fabric" in h.lower() for h in highlights))

        # Negative keyword in title
        neg_score, neg_blockers, _, _ = calculate_stack_fit("Frontend React Specialist", SAMPLE_HEALTHY_DESC)
        self.assertEqual(neg_score, 0)
        self.assertTrue(any("negative keyword" in b.lower() for b in neg_blockers))

    def test_eligibility_and_blockers(self):
        # Healthy remote
        score, blockers, _, highlights = calculate_eligibility_score(SAMPLE_HEALTHY_DESC, location="Remote - Brazil")
        self.assertGreaterEqual(score, 15)
        self.assertEqual(len(blockers), 0)

        # US Citizen / Clearance hard blocker
        blocked_desc = SAMPLE_HEALTHY_DESC + "\nRequirements: Must be a US citizen only with active secret clearance."
        block_score, block_blockers, _, _ = calculate_eligibility_score(blocked_desc, location="Remote")
        self.assertEqual(block_score, 0)
        self.assertTrue(any("security clearance" in b.lower() or "citizen" in b.lower() for b in block_blockers))

    def test_full_health_assessment(self):
        healthy_job = {
            "title": "Microsoft Fabric Data Engineer",
            "posted_at": "2026-09-26",
            "location": "Remote - Brazil",
            "company": "Slalom",
        }
        report = assess_job_health(healthy_job, description=SAMPLE_HEALTHY_DESC, today=self.today)
        self.assertTrue(report.is_healthy)
        self.assertGreaterEqual(report.score, 80)
        self.assertIn(report.grade, ["A+", "A"])
        self.assertEqual(len(report.blockers), 0)

        stale_job = {
            "title": "Data Engineer",
            "posted_at": "2026-08-01",  # 58 days ago
            "location": "São Paulo",
            "company": "Legacy Corp",
        }
        stale_report = assess_job_health(stale_job, description=SAMPLE_HEALTHY_DESC, today=self.today)
        self.assertFalse(stale_report.is_healthy)
        self.assertEqual(stale_report.grade, "F")
        self.assertTrue(any("aged out" in b.lower() for b in stale_report.blockers))

    def test_audit_progressive_freshness_fallback(self):
        import json
        import tempfile

        base_job = {
            "id": "job-1",
            "title": "Microsoft Fabric Data Engineer",
            "location": "Remote - Brazil",
            "company": "Slalom",
            "description": SAMPLE_HEALTHY_DESC,
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "jobs.json")

            # <= 24h job stops at 1 day window
            with open(db_path, "w", encoding="utf-8") as fh:
                json.dump([{**base_job, "posted_at": "2026-09-27"}], fh)
            audit_1d = audit_job_database(db_path, today=self.today)
            self.assertEqual(audit_1d["freshness_window_days"], 1)
            self.assertEqual(audit_1d["healthy_count"], 1)

            # 2-day job expands to 3 day window
            with open(db_path, "w", encoding="utf-8") as fh:
                json.dump([{**base_job, "posted_at": "2026-09-26"}], fh)
            audit_3d = audit_job_database(db_path, today=self.today)
            self.assertEqual(audit_3d["freshness_window_days"], 3)
            self.assertEqual(audit_3d["healthy_count"], 1)

            # 5-day job expands to 7 day window
            with open(db_path, "w", encoding="utf-8") as fh:
                json.dump([{**base_job, "posted_at": "2026-09-23"}], fh)
            audit_7d = audit_job_database(db_path, today=self.today)
            self.assertEqual(audit_7d["freshness_window_days"], 7)
            self.assertEqual(audit_7d["healthy_count"], 1)

            # 9-day job fails even at 7 day ceiling
            with open(db_path, "w", encoding="utf-8") as fh:
                json.dump([{**base_job, "posted_at": "2026-09-19"}], fh)
            audit_old = audit_job_database(db_path, today=self.today)
            self.assertEqual(audit_old["freshness_window_days"], 7)
            self.assertEqual(audit_old["healthy_count"], 0)
            self.assertEqual(audit_old["grades"]["F"], 1)


if __name__ == "__main__":
    unittest.main()
