import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from remote_filter import is_brazil_remote_eligible
from search_jobs import search_jobs
from health_checker import assess_job_health


class BrazilRemoteEligibilityTests(unittest.TestCase):
    def test_direct_brazil_remote(self):
        job = {
            "title": "Data Engineer",
            "company": "Tech Corp",
            "location": "Remote - Brazil",
            "body": "Python, SQL, Azure Data Factory, Databricks",
            "remoto": True,
        }
        eligible, reason = is_brazil_remote_eligible(job)
        self.assertTrue(eligible)
        self.assertIn("Brazil", reason)

    def test_latam_americas_remote(self):
        job = {
            "title": "Senior Analytics Engineer",
            "company": "Fintech Global",
            "location": "Remote - LatAm",
            "body": "We are expanding our Latin America data team. Remote work across Americas.",
            "remoto": True,
        }
        eligible, reason = is_brazil_remote_eligible(job)
        self.assertTrue(eligible)
        self.assertTrue("Latin America" in reason or "Americas" in reason)

    def test_worldwide_global_remote(self):
        job = {
            "title": "Lead Data Platform Engineer",
            "company": "Distributed Labs",
            "location": "Remote Worldwide",
            "body": "Work from anywhere in the world. Fully asynchronous team.",
            "remoto": True,
        }
        eligible, reason = is_brazil_remote_eligible(job)
        self.assertTrue(eligible)
        self.assertTrue("Worldwide" in reason or "Global" in reason)

    def test_contractor_platform_in_brazil(self):
        job = {
            "title": "Backend Python / Data Engineer",
            "company": "US Scaleup",
            "location": "Remote",
            "body": "We hire international talent and contractors in Brazil via Deel with USD compensation.",
            "remoto": True,
        }
        eligible, reason = is_brazil_remote_eligible(job)
        self.assertTrue(eligible)
        self.assertIn("contractor", reason.lower())

    def test_disqualified_us_only(self):
        job = {
            "title": "Staff Data Engineer",
            "company": "US Defense Co",
            "location": "Remote - US",
            "body": "US Only. Must reside in the US. Active Secret clearance required.",
            "remoto": True,
        }
        eligible, reason = is_brazil_remote_eligible(job)
        self.assertFalse(eligible)
        self.assertIn("Disqualified", reason)

    def test_disqualified_continental_us_only(self):
        job = {
            "title": "Fabric Data Engineer",
            "company": "American Health",
            "location": "Remote",
            "body": "Continental US only. Must reside in continental US.",
            "remoto": True,
        }
        eligible, reason = is_brazil_remote_eligible(job)
        self.assertFalse(eligible)
        self.assertIn("Disqualified", reason)

    def test_disqualified_uk_europe_hybrid(self):
        job = {
            "title": "Data Architect",
            "company": "London Bank",
            "location": "London, UK",
            "body": "Hybrid 3 days in London office. UK residents only.",
            "remoto": False,
        }
        eligible, reason = is_brazil_remote_eligible(job)
        self.assertFalse(eligible)
        self.assertIn("Disqualified", reason)

    def test_local_sao_paulo_hybrid(self):
        job = {
            "title": "Engenheiro de Dados Pleno",
            "company": "Banco Brasileiro",
            "location": "São Paulo, SP, Brazil",
            "body": "Modelo híbrido com atuação em São Paulo. Requisitos: Python e SQL.",
            "remoto": False,
        }
        eligible, reason = is_brazil_remote_eligible(job)
        self.assertTrue(eligible)
        self.assertTrue("Local Brazil" in reason or "São Paulo" in reason)

    def test_search_jobs_with_brazil_remote_filter(self):
        jobs = [
            {
                "title": "Data Engineer Brazil Remote",
                "company": "Co A",
                "location": "Remote - Brazil",
                "body": "Python SQL Microsoft Fabric",
                "remoto": True,
                "url": "https://example.com/a",
            },
            {
                "title": "Data Engineer US Only",
                "company": "Co B",
                "location": "Remote - US",
                "body": "US Only. Must reside in the US.",
                "remoto": True,
                "url": "https://example.com/b",
            },
            {
                "title": "Data Engineer Global",
                "company": "Co C",
                "location": "Remote",
                "body": "Work from anywhere in the world. Python Azure",
                "remoto": True,
                "url": "https://example.com/c",
            },
        ]

        results = search_jobs(jobs, query=None, brazil_remote=True)
        titles = [r["title"] for r in results]
        self.assertIn("Data Engineer Brazil Remote", titles)
        self.assertIn("Data Engineer Global", titles)
        self.assertNotIn("Data Engineer US Only", titles)

    def test_health_checker_assesses_brazil_remote(self):
        job_br = {
            "title": "Data Engineer",
            "company": "Tech Brazil",
            "location": "Remote - Brazil",
            "body": "Python and SQL. Microsoft Fabric experience preferred.",
            "remoto": True,
            "url": "https://example.com/br",
        }
        report = assess_job_health(job_br)
        self.assertTrue(report.is_brazil_remote)
        self.assertIn("Brazil", report.brazil_remote_reason)


if __name__ == "__main__":
    unittest.main()

