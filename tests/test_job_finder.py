import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from collect_jobs import collect_jobs_for_companies
from search_jobs import (
    build_job_insights,
    build_resume_prompt,
    find_jobs,
    find_jobs_with_fallback,
    load_jobs,
    normalize_job,
    save_qualified_jobs,
    summarize_lifecycle,
)


RAW_JOB = {
    "id": "abc-123",
    "title": "Senior Data Engineer - Microsoft Fabric",
    "company": "Contoso",
    "location": "Remote - Europe",
    "url": "https://jobs.example.com/123",
    "source": "LinkedIn",
    "posted_at": "2026-09-01",
    "scraped_at": "2026-09-14",
    "reposted": False,
    "status": "active",
    "description": "Data engineering with Fabric, Azure, SQL, Python, ETL pipelines, Power BI, KQL.",
}


class JobFinderTests(unittest.TestCase):
    def test_normalize_job_keeps_metadata_and_lifecycle(self):
        job = normalize_job(RAW_JOB)
        self.assertEqual(job["company"], "Contoso")
        self.assertEqual(job["market"], "Europe")
        self.assertEqual(job["status"], "active")
        self.assertIn("fabric", job["tags"])

    def test_find_jobs_scores_data_jobs_higher(self):
        jobs = [
            normalize_job(RAW_JOB),
            normalize_job({
                "id": "frontend-2",
                "title": "Frontend Engineer",
                "company": "Acme",
                "location": "Remote - US",
                "url": "https://jobs.example.com/456",
                "source": "LinkedIn",
                "posted_at": "2026-09-12",
                "scraped_at": "2026-09-14",
                "reposted": False,
                "status": "active",
                "description": "React TypeScript front-end mobile user interface work.",
            })
        ]
        ranked = find_jobs(jobs, query="data engineer", max_results=5)
        self.assertTrue(ranked)
        self.assertEqual(ranked[0]["company"], "Contoso")

    def test_lifecycle_summary_marks_fresh_and_reposted(self):
        fresh = summarize_lifecycle({"days_since_first_seen": 5, "reposted": False})
        self.assertIn("fresh", fresh.lower())
        reposted = summarize_lifecycle({"days_since_first_seen": 16, "reposted": True})
        self.assertIn("reposted", reposted.lower())

    def test_resume_prompt_uses_job_context(self):
        prompt = build_resume_prompt(normalize_job(RAW_JOB))
        self.assertIn("Fabric", prompt)
        self.assertIn("resume", prompt.lower())

    def test_job_insights_explain_fit_and_next_action(self):
        job = normalize_job(RAW_JOB)
        job["score"] = 120
        job["matched"] = ["fabric", "azure", "python"]
        insights = build_job_insights(job)
        self.assertEqual(insights["fit"], "strong")
        self.assertIn("Fabric and Azure", insights["strengths"])
        self.assertTrue(insights["next_action"])

    def test_save_qualified_jobs_merges_without_duplicates(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "qualified_jobs.json")
            job = normalize_job(RAW_JOB)
            job["score"] = 120
            job["matched"] = ["fabric", "azure"]
            self.assertEqual(save_qualified_jobs([job], path=path), 1)
            self.assertEqual(save_qualified_jobs([job], path=path), 1)
            with open(path, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["id"], "abc-123")
            self.assertIn("insights", saved[0])

    def test_load_jobs_auto_reads_source_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = os.path.join(tmpdir, "sources")
            os.makedirs(source_dir, exist_ok=True)
            target_path = os.path.join(tmpdir, "jobs.json")
            with open(os.path.join(source_dir, "jobs.json"), "w", encoding="utf-8") as fh:
                json.dump([
                    {
                        "id": "auto-001",
                        "title": "Senior Data Engineer",
                        "company": "Auto Co",
                        "location": "Remote - US",
                        "url": "https://example.com/auto/001",
                        "source": "auto-import",
                        "status": "active",
                        "description": "Azure SQL Python Fabric ETL",
                    }
                ], fh)

            jobs = load_jobs(path=target_path, source_dir=source_dir)
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0]["company"], "Auto Co")

    def test_collect_jobs_for_companies_uses_public_ats_metadata(self):
        def fake_probe(company_name):
            return {
                "greenhouse": [{
                    "title": "Senior Data Engineer",
                    "location": "Remote - US",
                    "url": "https://example.com/jobs/001",
                    "posted": "2026-09-10",
                    "body": "Python Azure Microsoft Fabric ETL SQL",
                }]
            }

        jobs = collect_jobs_for_companies(["example company"], fetcher=fake_probe)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["company"], "example company")
        self.assertEqual(jobs[0]["title"], "Senior Data Engineer")
        self.assertIn("fabric", jobs[0]["tags"])

    def test_collect_jobs_for_companies_filters_keyword_and_location(self):
        def fake_fetcher(company_name):
            return [
                {
                    "title": "Data Engineer",
                    "location": "São Paulo, Brazil",
                    "url": "https://example.com/jobs/data",
                    "description": "Python and SQL",
                },
                {
                    "title": "Frontend Engineer",
                    "location": "Remote - US",
                    "url": "https://example.com/jobs/frontend",
                    "description": "React and TypeScript",
                },
            ]

        jobs = collect_jobs_for_companies(
            ["example company"],
            fetcher=fake_fetcher,
            keyword="data engineer",
            location="São Paulo",
        )
        self.assertEqual([job["title"] for job in jobs], ["Data Engineer"])

    def test_find_jobs_with_fallback_escalates_1_3_7(self):
        from datetime import date

        today = date(2026, 9, 28)

        def make_job(posted_at):
            return normalize_job({
                **RAW_JOB,
                "posted_at": posted_at,
                "scraped_at": today.isoformat(),
            })

        res_1d, win_1d = find_jobs_with_fallback([make_job("2026-09-28")], today=today)
        self.assertEqual(win_1d, 1)
        self.assertEqual(len(res_1d), 1)

        res_3d, win_3d = find_jobs_with_fallback([make_job("2026-09-26")], today=today)
        self.assertEqual(win_3d, 3)
        self.assertEqual(len(res_3d), 1)

        res_7d, win_7d = find_jobs_with_fallback([make_job("2026-09-23")], today=today)
        self.assertEqual(win_7d, 7)
        self.assertEqual(len(res_7d), 1)

        res_old, win_old = find_jobs_with_fallback([make_job("2026-09-19")], today=today)
        self.assertEqual(win_old, 7)
        self.assertEqual(res_old, [])


if __name__ == "__main__":
    unittest.main()
