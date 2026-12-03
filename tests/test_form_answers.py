import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from form_answers import FormAnswerer


class FormAnswererTests(unittest.TestCase):
    def setUp(self):
        self.mock_profile = {
            "identidade": {
                "nome": "Gabriel Carmona Bittencourt",
                "email": "gabrielcarmona.py@gmail.com",
                "telefone": "+55 11 99999-9999",
                "localizacao": "São Paulo, São Paulo, Brasil",
                "linkedin": "https://www.linkedin.com/in/gabriel-carmona-py765/",
                "github": "https://github.com/gabrielcarmona",
            },
            "carreira": {
                "anos_de_experiencia": 2.5,
                "cargo_atual": "Data Engineering Analyst",
                "empresa_atual": "Avanade",
            },
            "stack": {
                "tem": {
                    "python": "\\bpython\\b",
                    "sql": "\\bsql\\b",
                    "fabric": "microsoft fabric",
                    "azure": "azure",
                }
            },
        }
        self.answerer = FormAnswerer(self.mock_profile)

    def test_answer_numeric_skills(self):
        # Python experience
        years_py = self.answerer.answer_numeric("How many years of work experience do you have with Python?")
        self.assertEqual(years_py, 2)

        # Microsoft Fabric experience
        years_fab = self.answerer.answer_numeric("How many years of Microsoft Fabric experience do you have?")
        self.assertEqual(years_fab, 2)

        # Total experience
        years_tot = self.answerer.answer_numeric("Total years of professional work experience?")
        self.assertEqual(years_tot, 2)

        # Notice period
        notice = self.answerer.answer_numeric("Notice period in weeks:")
        self.assertEqual(notice, 2)

    def test_answer_radio_authorization_and_sponsorship(self):
        # Work authorization
        auth_opt = ["Yes", "No"]
        res_auth = self.answerer.answer_radio("Are you legally authorized to work in Brazil?", auth_opt)
        self.assertEqual(res_auth, "Yes")

        # Visa sponsorship
        res_spons = self.answerer.answer_radio("Will you now or in the future require visa sponsorship?", auth_opt)
        self.assertEqual(res_spons, "No")

        # Remote work
        res_remote = self.answerer.answer_radio("Are you comfortable working in a fully remote environment?", auth_opt)
        self.assertEqual(res_remote, "Yes")

        # Background check
        res_bg = self.answerer.answer_radio("Are you willing to undergo a pre-employment background check?", auth_opt)
        self.assertEqual(res_bg, "Yes")

    def test_answer_radio_languages(self):
        opts = ["Novice", "Intermediate", "Professional Working", "Fluent", "Native"]
        res_eng = self.answerer.answer_radio("What is your proficiency level in English?", opts)
        self.assertIn(res_eng, ["Fluent", "Professional Working"])

        res_pt = self.answerer.answer_radio("Proficiência em Português:", ["Básico", "Intermediário", "Avançado", "Nativo"])
        self.assertEqual(res_pt, "Nativo")

    def test_answer_text_fields(self):
        # Contact info
        self.assertIn("São Paulo", self.answerer.answer_text("Current city / location"))
        self.assertEqual(self.answerer.answer_text("LinkedIn URL"), "https://www.linkedin.com/in/gabriel-carmona-py765/")
        self.assertEqual(self.answerer.answer_text("Current Employer"), "Avanade")
        self.assertEqual(self.answerer.answer_text("Current Title"), "Data Engineering Analyst")


if __name__ == "__main__":
    unittest.main()
