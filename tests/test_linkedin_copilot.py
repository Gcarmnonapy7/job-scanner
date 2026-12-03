#!/usr/bin/env python3
import datetime
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

AQUI = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(AQUI)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from linkedin_auto_apply import DEFAULT_RESUME_EN, DEFAULT_RESUME_PT
from linkedin_copilot import (
    LinkedInCopilot,
    load_copilot_history,
    load_target_jobs,
    record_copilot_action,
)


class TestLinkedInCopilot(unittest.TestCase):
    def test_copilot_history_recording(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            hist_file = os.path.join(tmpdir, "test_copilot_history.json")
            job = {
                "id": "job-101",
                "title": "Fabric Data Engineer",
                "company": "Avanade",
                "url": "https://linkedin.com/jobs/view/101",
            }
            record_copilot_action("saved", job, path=hist_file)
            history = load_copilot_history(hist_file)
            self.assertEqual(len(history["saved"]), 1)
            self.assertEqual(history["saved"][0]["id"], "job-101")

            # Duplicate recording should not create second entry
            record_copilot_action("saved", job, path=hist_file)
            history_recheck = load_copilot_history(hist_file)
            self.assertEqual(len(history_recheck["saved"]), 1)

    def test_load_target_jobs_filters_and_sorts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            jobs_file = os.path.join(tmpdir, "test_jobs.json")
            today_str = datetime.date.today().isoformat()
            sample_jobs = [
                {
                    "title": "Junior React Dev",
                    "company": "Acme",
                    "posted_at": today_str,
                    "body": "React frontend css html javascript ui development for mobile and web applications.",
                },
                {
                    "title": "Microsoft Fabric Data Engineer",
                    "company": "CloudCo",
                    "posted_at": today_str,
                    "body": "We are seeking a Senior Data Engineer skilled in Python, SQL, Microsoft Fabric, Azure Data Factory, PySpark, and Lakehouse architectures to build scalable data platforms.",
                },
            ]
            with open(jobs_file, "w", encoding="utf-8") as fh:
                json.dump(sample_jobs, fh)

            loaded = load_target_jobs(file_path=jobs_file, min_health_score=50, limit=5)
            self.assertTrue(len(loaded) >= 1)
            self.assertEqual(loaded[0]["title"], "Microsoft Fabric Data Engineer")

    def test_load_target_jobs_progressive_fallback(self):
        today = datetime.date(2026, 9, 28)
        base_desc = (
            "Senior Data Engineer with Microsoft Fabric, Azure Data Factory, Python, "
            "SQL, PySpark, Lakehouse, ETL pipelines, and Power BI experience."
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            jobs_file = os.path.join(tmpdir, "fallback_jobs.json")

            # 2 days ago -> expands 1d -> 3d
            with open(jobs_file, "w", encoding="utf-8") as fh:
                json.dump([{
                    "title": "Microsoft Fabric Data Engineer",
                    "company": "CloudCo",
                    "location": "Remote - Brazil",
                    "posted_at": "2026-09-26",
                    "body": base_desc,
                }], fh)
            loaded_3d = load_target_jobs(file_path=jobs_file, min_health_score=50, limit=5, today=today)
            self.assertEqual(len(loaded_3d), 1)
            self.assertEqual(loaded_3d[0]["freshness_window_days"], 3)

            # 5 days ago -> expands 1d -> 3d -> 7d
            with open(jobs_file, "w", encoding="utf-8") as fh:
                json.dump([{
                    "title": "Microsoft Fabric Data Engineer",
                    "company": "CloudCo",
                    "location": "Remote - Brazil",
                    "posted_at": "2026-09-23",
                    "body": base_desc,
                }], fh)
            loaded_7d = load_target_jobs(file_path=jobs_file, min_health_score=50, limit=5, today=today)
            self.assertEqual(len(loaded_7d), 1)
            self.assertEqual(loaded_7d[0]["freshness_window_days"], 7)

            # 9 days ago -> exceeds 7-day ceiling
            with open(jobs_file, "w", encoding="utf-8") as fh:
                json.dump([{
                    "title": "Microsoft Fabric Data Engineer",
                    "company": "CloudCo",
                    "location": "Remote - Brazil",
                    "posted_at": "2026-09-19",
                    "body": base_desc,
                }], fh)
            loaded_old = load_target_jobs(file_path=jobs_file, min_health_score=50, limit=5, today=today)
            self.assertEqual(loaded_old, [])

    def test_save_job_to_account_interaction(self):
        copilot = LinkedInCopilot()
        mock_page = MagicMock()
        mock_btn = MagicMock()
        mock_btn.count.return_value = 1
        mock_btn.is_visible.return_value = True
        mock_btn.inner_text.return_value = "Save"
        mock_btn.get_attribute.return_value = "Save job"

        mock_page.locator.return_value.first = mock_btn

        success = copilot.save_job_to_account(mock_page)
        self.assertTrue(success)
        mock_btn.click.assert_called_once()

    def test_save_job_already_saved_detection(self):
        copilot = LinkedInCopilot()
        mock_page = MagicMock()
        mock_btn = MagicMock()
        mock_btn.count.return_value = 1
        mock_btn.is_visible.return_value = True
        mock_btn.inner_text.return_value = "Unsave"
        mock_btn.get_attribute.return_value = "Unsave job"

        mock_page.locator.return_value.first = mock_btn

        success = copilot.save_job_to_account(mock_page)
        self.assertTrue(success)
        mock_btn.click.assert_not_called()

    def test_resolve_resume_selects_pt_or_en_by_job_language(self):
        copilot = LinkedInCopilot()

        pt_job = {
            "title": "Engenheiro de Dados Sênior",
            "location": "São Paulo, Brazil",
            "description": "Requisitos: experiência com Python, SQL, Azure e benefícios CLT.",
        }
        en_job = {
            "title": "Senior Data Engineer",
            "location": "Remote - Brazil",
            "description": "Requirements: experience with Python, SQL, and Microsoft Fabric.",
        }

        self.assertEqual(copilot.resolve_resume(pt_job), DEFAULT_RESUME_PT)
        self.assertEqual(copilot.resolve_resume(en_job), DEFAULT_RESUME_EN)


if __name__ == "__main__":
    unittest.main()
