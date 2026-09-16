import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from search_jobs import match_job, search_jobs


SAMPLE_JOBS = [
    {
        "title": "Senior Data Engineer - Microsoft Fabric",
        "company": "Contoso",
        "company_slug": "contoso",
        "location": "Remote - Europe",
        "body": "Python SQL PySpark Microsoft Fabric Azure Data Factory KQL Power BI",
        "url": "https://example.com/1",
        "ats": "greenhouse",
        "slug": "contoso",
        "job_id": "1",
        "remoto": True,
    },
    {
        "title": "Data Analyst",
        "company": "Figma",
        "company_slug": "figma",
        "location": "São Paulo, Brazil",
        "body": "SQL Power BI dashboards reporting",
        "url": "https://example.com/2",
        "ats": "lever",
        "slug": "figma",
        "job_id": "2",
        "remoto": False,
    },
    {
        "title": "Frontend Engineer",
        "company": "Acme",
        "company_slug": "acme",
        "location": "Remote - US",
        "body": "React TypeScript JavaScript frontend development",
        "url": "https://example.com/3",
        "ats": "ashby",
        "slug": "acme",
        "job_id": "3",
        "remoto": True,
    },
    {
        "title": "Data Engineer - Azure",
        "company": "Northwind",
        "company_slug": "northwind",
        "location": "Berlin, Germany",
        "body": "Requires US citizenship and no visa sponsorship. Python SQL Azure Data Factory",
        "url": "https://example.com/4",
        "ats": "greenhouse",
        "slug": "northwind",
        "job_id": "4",
        "remoto": False,
    },
]


class SearchJobsTests(unittest.TestCase):
    def test_match_job_prefers_data_engineering_jobs(self):
        best = max(SAMPLE_JOBS, key=lambda j: match_job(j)[0])
        self.assertIn("Data Engineer", best["title"])

    def test_search_jobs_filters_and_orders_results(self):
        results = search_jobs(SAMPLE_JOBS, query="fabric", max_results=5)
        self.assertTrue(results)
        self.assertEqual(results[0]["title"], "Senior Data Engineer - Microsoft Fabric")
        self.assertNotIn("Frontend Engineer", [r["title"] for r in results])


if __name__ == "__main__":
    unittest.main()
