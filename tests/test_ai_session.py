import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai_session import (
    JobAnalyzer,
    ResumeGenerator,
    load_profile,
    run_session,
    slugify,
)

SAMPLE_JOB = {
    "id": "linkedin-4462084124",
    "external_id": "4462084124",
    "title": "Senior Data Engineer - Microsoft Fabric & Azure",
    "company": "Contoso Enterprise",
    "location": "Remote - Brazil",
    "url": "https://www.linkedin.com/jobs/view/4462084124",
    "source": "linkedin",
    "posted_at": "2026-09-18",
    "description": (
        "Contoso is seeking a Senior Data Engineer to architect enterprise Lakehouse solutions. "
        "Key requirements: Microsoft Fabric, Azure Data Factory, Synapse, SQL, Python, and Power BI semantic modeling. "
        "You will design ETL/ELT pipelines, optimize Delta tables, and collaborate with business stakeholders."
    ),
    "score": 110,
}


class AISessionTests(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile()

    def test_slugify(self):
        self.assertEqual(slugify("Contoso Cloud!"), "contoso-cloud")
        self.assertEqual(slugify("Data & Analytics"), "data-analytics")

    def test_job_analyzer_extracts_tech_and_seniority(self):
        analyzer = JobAnalyzer(SAMPLE_JOB, self.profile)
        analysis = analyzer.assess_fit()

        self.assertEqual(analysis["company"], "Contoso Enterprise")
        self.assertEqual(analysis["seniority_required"], "Senior")
        self.assertIn("fabric", analysis["matched_tech"])
        self.assertIn("azure", analysis["matched_tech"])
        self.assertIn("python", analysis["matched_tech"])
        self.assertIn("sql", analysis["matched_tech"])
        self.assertIn("powerbi", analysis["matched_tech"])
        self.assertTrue(len(analysis["strategic_positioning"]) > 0)

    def test_resume_generator_builds_markdown_and_html(self):
        analyzer = JobAnalyzer(SAMPLE_JOB, self.profile)
        analysis = analyzer.assess_fit()
        generator = ResumeGenerator(analysis, self.profile)

        summary = generator.generate_summary()
        self.assertIn("Avanade", summary)
        self.assertIn("Contoso Enterprise", summary)
        self.assertIn("Microsoft Fabric", summary)

        md = generator.build_markdown_resume()
        self.assertIn("# Gabriel Carmona Bittencourt", md)
        self.assertIn("Professional Summary", md)
        self.assertIn("Core Competencies", md)
        self.assertIn("Avanade", md)
        self.assertIn("FIAP", md)

        html_doc = generator.build_html_resume()
        self.assertIn("<!DOCTYPE html>", html_doc)
        self.assertIn("Gabriel Carmona Bittencourt", html_doc)
        self.assertIn("Microsoft Fabric", html_doc)
        self.assertIn("Core Competencies", html_doc)

        cover_letter = generator.build_cover_letter()
        self.assertIn("Contoso Enterprise", cover_letter)
        self.assertIn("Avanade", cover_letter)

        prompt = generator.build_agent_session_prompt()
        self.assertIn("Senior Data Engineer", prompt)

    def test_run_session_creates_output_artifacts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = run_session(SAMPLE_JOB, profile=self.profile, output_dir=tmpdir)
            self.assertTrue(os.path.isdir(result["job_dir"]))

            for file_key in ["resume_md", "resume_html", "cover_letter", "analysis_json", "agent_prompt"]:
                path = result["files"][file_key]
                self.assertTrue(os.path.isfile(path), f"Missing artifact: {path}")

            with open(result["files"]["analysis_json"], "r", encoding="utf-8") as fh:
                saved_analysis = json.load(fh)
            self.assertEqual(saved_analysis["company"], "Contoso Enterprise")


if __name__ == "__main__":
    unittest.main()

