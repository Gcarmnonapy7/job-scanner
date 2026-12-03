import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from linkedin_auto_apply import (
    DEFAULT_RESUME_EN,
    DEFAULT_RESUME_PT,
    LinkedInAutoApplier,
    detect_job_language,
    load_applied_jobs,
    save_applied_job,
)


class LinkedInAutoApplyTests(unittest.TestCase):
    def test_build_search_url_includes_easy_apply_and_health_rules(self):
        applier = LinkedInAutoApplier(
            keyword="data engineer",
            location="Brazil",
            remote=True,
        )
        url = applier.build_search_url()

        self.assertIn("keywords=data+engineer", url)
        self.assertIn("location=Brazil", url)
        self.assertIn("f_AL=true", url)        # Easy apply filter
        self.assertIn("f_TPR=r86400", url)     # 24h initial freshness window
        self.assertIn("f_WT=2", url)           # Remote filter

        self.assertIn("f_TPR=r259200", applier.build_search_url(max_age_days=3))
        self.assertIn("f_TPR=r604800", applier.build_search_url(max_age_days=7))

    def test_get_freshness_windows_default_and_override(self):
        default_applier = LinkedInAutoApplier()
        self.assertEqual(default_applier.get_freshness_windows(), (1, 3, 7))

        override_applier = LinkedInAutoApplier(max_age_days=3)
        self.assertEqual(override_applier.get_freshness_windows(), (3,))

    def test_detect_job_language_pt_and_en(self):
        self.assertEqual(
            detect_job_language(
                "Engenheiro de Dados Pleno",
                "Requisitos: experiência com Python, SQL, Azure e benefícios CLT remoto.",
                "São Paulo, Brazil",
            ),
            "pt",
        )
        self.assertEqual(
            detect_job_language(
                "Senior Data Engineer",
                "Requirements: experience with Python, SQL, Microsoft Fabric, and remote pipelines.",
                "Remote - Brazil",
            ),
            "en",
        )
        # English title with Portuguese description -> detects PT-BR
        self.assertEqual(
            detect_job_language(
                "Data Engineer",
                "Sobre a vaga: estamos buscando profissional com requisitos e experiência em dados e SQL.",
                "Brazil",
            ),
            "pt",
        )

    def test_default_resumes_point_to_resumes_folder_and_exist(self):
        self.assertEqual(os.path.basename(DEFAULT_RESUME_PT), "Gabriel_Carmona_CV_Data_Engineer.pdf")
        self.assertEqual(os.path.basename(DEFAULT_RESUME_EN), "Gabriel_Carmona_CV_Data_Engineer_EN.pdf")
        self.assertTrue(os.path.isfile(DEFAULT_RESUME_PT), f"Missing PT resume: {DEFAULT_RESUME_PT}")
        self.assertTrue(os.path.isfile(DEFAULT_RESUME_EN), f"Missing EN resume: {DEFAULT_RESUME_EN}")

    def test_hourly_slots_and_resume_selection(self):
        applier = LinkedInAutoApplier()
        self.assertEqual(applier.cooldown_minutes, 60)
        self.assertEqual(applier.max_total_applies, 2)

        slots = applier.get_hourly_slots()
        self.assertEqual(len(slots), 2)
        self.assertEqual(slots[0]["lang"], "pt")
        self.assertEqual(slots[0]["resume"], DEFAULT_RESUME_PT)
        self.assertEqual(slots[1]["lang"], "en")
        self.assertEqual(slots[1]["resume"], DEFAULT_RESUME_EN)

    def test_is_candidate_eligible_filters_language_blockers_and_negative_roles(self):
        applier = LinkedInAutoApplier(brazil_remote=True)

        ok_pt, _ = applier.is_candidate_eligible(
            "Engenheiro de Dados Pleno",
            "Vaga remota no Brasil com experiência em Python, SQL e Microsoft Fabric.",
            "Remote - Brazil",
            target_lang="pt",
        )
        self.assertTrue(ok_pt)

        ok_en, _ = applier.is_candidate_eligible(
            "Data Engineer",
            "Requirements: experience with Python, SQL, Fabric pipelines. Remote Brazil.",
            "Remote - Brazil",
            target_lang="en",
        )
        self.assertTrue(ok_en)

        # Language mismatch
        bad_lang, msg_lang = applier.is_candidate_eligible(
            "Senior Data Engineer",
            "Requirements: experience with Python, SQL, Fabric pipelines.",
            "Remote - Brazil",
            target_lang="pt",
        )
        self.assertFalse(bad_lang)
        self.assertIn("Language mismatch", msg_lang)

        # Negative title
        bad_role, _ = applier.is_candidate_eligible(
            "Frontend React Engineer",
            "Requirements: experience with React, CSS, remote work.",
            "Remote - Brazil",
            target_lang="en",
        )
        self.assertFalse(bad_role)

        # Hard legal blocker
        bad_blocker, _ = applier.is_candidate_eligible(
            "Data Engineer",
            "Requirements: must be a US citizen with active secret clearance.",
            "Remote - US",
            target_lang="en",
        )
        self.assertFalse(bad_blocker)

    def test_save_and_load_applied_jobs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "applied_jobs.json")
            self.assertEqual(load_applied_jobs(db_path), [])

            sample_job = {
                "id": "123456",
                "title": "Data Engineer",
                "company": "Contoso",
                "status": "submitted",
            }
            save_applied_job(sample_job, path=db_path)

            loaded = load_applied_jobs(db_path)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["id"], "123456")
            self.assertEqual(loaded[0]["company"], "Contoso")


if __name__ == "__main__":
    unittest.main()
