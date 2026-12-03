#!/usr/bin/env python3
"""Standard Question Answerer for LinkedIn Easy Apply forms.

Resolves dynamic screening questions (years of experience, authorization, sponsorship,
languages, salary, commute) based on the candidate's profile in profile.json.
"""

import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

AQUI = os.path.dirname(os.path.abspath(__file__))
PROFILE_PATH = os.path.join(AQUI, "profile.json")


def load_profile_data() -> Dict[str, Any]:
    """Load profile data from profile.json."""
    if os.path.exists(PROFILE_PATH):
        try:
            with open(PROFILE_PATH, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    return {}


class FormAnswerer:
    """Answers common job application screening questions automatically."""

    def __init__(self, profile: Optional[Dict[str, Any]] = None, profile_path: Optional[str] = None):
        if profile is not None:
            self.profile = profile
        elif profile_path and os.path.exists(profile_path):
            with open(profile_path, "r", encoding="utf-8") as fh:
                self.profile = json.load(fh)
        else:
            self.profile = load_profile_data()
        self.ident = self.profile.get("identidade", {})
        self.carreira = self.profile.get("carreira", {})
        self.prioridade = self.profile.get("prioridade", {})
        self.stack = self.profile.get("stack", {})

        # Default numbers
        self.years_experience = float(self.carreira.get("anos_de_experiencia") or 2.5)

        # Primary skills that map to candidate's experience years
        self.primary_skills = {
            "python": self.years_experience,
            "sql": self.years_experience,
            "fabric": 2.0,
            "microsoft fabric": 2.0,
            "azure": self.years_experience,
            "azure data factory": self.years_experience,
            "synapse": 2.0,
            "databricks": 2.0,
            "spark": 2.0,
            "pyspark": 2.0,
            "power bi": self.years_experience,
            "powerbi": self.years_experience,
            "etl": self.years_experience,
            "elt": self.years_experience,
            "data pipeline": self.years_experience,
            "pipelines": self.years_experience,
            "data warehouse": self.years_experience,
            "data warehousing": self.years_experience,
            "lakehouse": 2.0,
            "data engineering": self.years_experience,
            "data engineer": self.years_experience,
            "git": self.years_experience,
            "docker": 1.5,
            "dbt": 1.5,
            "airflow": 1.5,
            "kql": 1.5,
            "kusto": 1.5,
            "t-sql": self.years_experience,
            "postgresql": 2.0,
            "postgres": 2.0,
        }

    def answer_numeric(self, question: str) -> Optional[int]:
        """Answer a numeric/integer question (e.g. years of experience, GPA, notice period)."""
        q = question.lower().strip()

        # Notice period / availability in weeks/days
        if any(term in q for term in ["notice period", "aviso", "weeks", "how soon"]):
            if "week" in q:
                return 2
            if "day" in q:
                return 15

        # Years of experience check
        if any(term in q for term in ["how many years", "quantos anos", "years of experience", "anos de experiência"]):
            # Check for specific skill in question
            for skill, years in self.primary_skills.items():
                if re.search(rf"\b{re.escape(skill)}\b", q):
                    return round(years)

            # Check if general total experience
            if any(term in q for term in ["work experience", "total", "geral", "profissional", "overall"]):
                return round(self.years_experience)

            # Fallback for general data engineering / software
            if "engineer" in q or "data" in q or "dados" in q:
                return round(self.years_experience)

            # Secondary/unfamiliar skills
            return 1

        # GPA / Grade question
        if "gpa" in q:
            return None

        # Fallback to total years if general
        if "year" in q or "ano" in q:
            return round(self.years_experience)

        return None

    def answer_radio(self, question: str, options: List[str]) -> Optional[str]:
        """Select best matching option for radio/dropdown question."""
        q = question.lower().strip()
        opts_lower = {opt.lower().strip(): opt for opt in options}

        # Work Authorization (Brazil)
        if any(term in q for term in ["authorized to work", "legally authorized", "autorizado a trabalhar"]):
            if any(term in q for term in ["brazil", "brasil"]):
                return self._pick_yes(options)
            # General remote / current country
            return self._pick_yes(options)

        # Visa Sponsorship
        if any(term in q for term in ["sponsorship", "patrocínio", "visa", "visto"]):
            # "Will you now or in the future require sponsorship?"
            # For remote roles from Brazil, the answer is typically "No"
            if any(term in q for term in ["require", "need", "precisa", "necessita"]):
                return self._pick_no(options)
            # "Are you willing to relocate with sponsorship?"
            if "relocate" in q or "realocação" in q:
                return self._pick_yes(options)

        # Comfortable with remote / hybrid
        if any(term in q for term in ["remote", "remoto", "hybrid", "híbrido", "teletrabalho"]):
            return self._pick_yes(options)

        # Willing to undergo background check / drug test
        if any(term in q for term in ["background check", "antecedentes", "screening"]):
            return self._pick_yes(options)

        # 18 years or older
        if any(term in q for term in ["18 years", "18 anos", "age", "maior de idade"]):
            return self._pick_yes(options)

        # English Proficiency
        if "english" in q or "inglês" in q:
            for opt_l, orig in opts_lower.items():
                if any(term in opt_l for term in ["fluent", "fluente", "c1", "professional", "avançado", "advanced", "native"]):
                    return orig
            for opt_l, orig in opts_lower.items():
                if any(term in opt_l for term in ["intermediate", "intermediário", "conversational"]):
                    return orig

        # Portuguese Proficiency
        if "portuguese" in q or "português" in q:
            for opt_l, orig in opts_lower.items():
                if any(term in opt_l for term in ["native", "nativo", "fluent", "fluente"]):
                    return orig

        # Education level
        if any(term in q for term in ["education", "degree", "diploma", "escolaridade", "formação"]):
            for opt_l, orig in opts_lower.items():
                if any(term in opt_l for term in ["bachelor", "bacharel", "undergraduate", "ensino superior", "college"]):
                    return orig

        # Prior employment with company
        if any(term in q for term in ["previously employed", "worked for", "já trabalhou"]):
            return self._pick_no(options)

        # Non-compete agreement
        if "non-compete" in q or "non compete" in q or "nda" in q:
            return self._pick_no(options)

        return None

    def answer_text(self, question: str) -> Optional[str]:
        """Answer free-form text input questions."""
        q = question.lower().strip()

        # Phone
        if any(term in q for term in ["phone", "telefone", "mobile", "celular"]):
            return self.ident.get("telefone", "+55 11 90000-0000")

        # LinkedIn Profile
        if "linkedin" in q:
            return self.ident.get("linkedin", "https://www.linkedin.com/in/gabriel-carmona-py765/")

        # GitHub Profile
        if "github" in q:
            return self.ident.get("github", "https://github.com/gabrielcarmona")

        # City / Location
        if any(term in q for term in ["city", "cidade", "location", "localização"]):
            return "São Paulo, Brazil"

        # Current Company
        if any(term in q for term in ["current company", "empresa atual", "employer"]):
            return self.carreira.get("empresa_atual", "Avanade")

        # Current Title
        if any(term in q for term in ["current title", "cargo atual", "current role"]):
            return self.carreira.get("cargo_atual", "Data Engineering Analyst")

        # Salary expectations
        if any(term in q for term in ["salary", "salário", "compensation", "pretensão", "rate"]):
            return "Open to discussion / market rate"

        # Notice period
        if any(term in q for term in ["notice period", "aviso prévio", "availability", "disponibilidade"]):
            return "2 weeks"

        return None

    def _pick_yes(self, options: List[str]) -> Optional[str]:
        for opt in options:
            if opt.lower().strip() in ["yes", "sim", "true", "y"]:
                return opt
        return options[0] if options else None

    def _pick_no(self, options: List[str]) -> Optional[str]:
        for opt in options:
            if opt.lower().strip() in ["no", "não", "nao", "false", "n"]:
                return opt
        return options[-1] if options else None
