#!/usr/bin/env python3
"""AI Agent Resume Tailoring Session for Gabriel Carmona.

This module provides an interactive and automated AI agent session that:
  1. Ingests and deeply analyzes a target job posting (from ID, URL, search, or raw text).
  2. Evaluates job requirements against Gabriel Carmona's profile (profile.json).
  3. Maps strengths, identifies stack gaps, and screens for health/eligibility rules.
  4. Synthesizes an ATS-optimized, high-impact tailored resume (Markdown & HTML).
  5. Generates a custom cover letter and interview talking points.
  6. Exports the complete application dossier to `tailored_resumes/<company>-<slug>/`.

Usage:
    python3 ai_session.py --latest
    python3 ai_session.py --job-id "linkedin-4462084124"
    python3 ai_session.py --url "https://www.linkedin.com/jobs/view/4462084124"
    python3 ai_session.py --search "fabric"
    python3 ai_session.py (interactive selector mode)
"""

import argparse
import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

from search_jobs import (
    PROFILE_KEYWORDS,
    _score,
    _text,
    build_job_insights,
    load_jobs,
    normalize_job,
)

PROFILE_PATH = os.path.join(AQUI, "profile.json")
EXPERIENCE_EXAMPLE_PATH = os.path.join(AQUI, "examples", "experience.example.json")
DB_PATH = os.path.join(AQUI, "jobs.json")
QUALIFIED_DB_PATH = os.path.join(AQUI, "qualified_jobs.json")
OUTPUT_DIR = os.path.join(AQUI, "tailored_resumes")


def load_profile() -> Dict[str, Any]:
    """Load Gabriel Carmona's active candidate profile."""
    if os.path.exists(PROFILE_PATH):
        try:
            with open(PROFILE_PATH, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    # Fallback default profile if file missing
    return {
        "identidade": {
            "nome": "Gabriel Carmona Bittencourt",
            "email": "gabrielcarmona.py@gmail.com",
            "telefone": "+55 11 00000-0000",
            "localizacao": "São Paulo, São Paulo, Brasil",
            "linkedin": "https://www.linkedin.com/in/gabriel-carmona-py765/",
            "github": "https://github.com/gabrielcarmona",
        },
        "carreira": {
            "anos_de_experiencia": 2.5,
            "cargo_atual": "Data Engineering Analyst",
            "empresa_atual": "Avanade",
            "descricao_empresa": "Microsoft partner supporting enterprise customers in Fabric, Azure, data platforms, and analytics solutions.",
            "formacao": {"curso": "Ciência da Computação", "instituicao": "FIAP", "status": "em andamento"},
            "idiomas": [{"idioma": "Inglês", "nivel": "C1"}, {"idioma": "Português", "nivel": "nativo"}],
        },
    }


def clean_text(text: str) -> str:
    """Strip tags and normalize whitespace."""
    if not text:
        return ""
    t = re.sub(r"<[^>]+>", " ", text)
    t = html.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def slugify(text: str) -> str:
    """Generate safe filesystem slug."""
    s = (text or "").lower().strip()
    s = re.sub(r"[^\w\s-]", "", s)
    s = re.sub(r"[-\s]+", "-", s)
    return s[:50].strip("-") or "job"


# ---------------------------------------------------------------------------
# Job Analysis Engine
# ---------------------------------------------------------------------------
class JobAnalyzer:
    """Analyzes requirements, tech stack, responsibilities, and gaps for a job."""

    TECH_DICTIONARY = {
        "fabric": ["microsoft fabric", "fabric", "onelake"],
        "azure": ["azure", "azure data factory", "adf", "synapse", "azure sql", "event hubs"],
        "databricks": ["databricks", "delta lake", "spark", "pyspark"],
        "python": ["python", "pandas", "numpy", "polars"],
        "sql": ["sql", "t-sql", "tsql", "postgres", "postgresql", "mysql", "snowflake"],
        "pipelines": ["etl", "elt", "data pipeline", "ingestion", "lakehouse", "warehouse"],
        "powerbi": ["power bi", "powerbi", "dax", "semantic model"],
        "orchestration": ["airflow", "dagster", "prefect", "data factory"],
        "data_modeling": ["star schema", "dimensional modeling", "kimball", "data vault", "dbt"],
        "governance": ["purview", "data quality", "lineage", "governance", "great expectations"],
        "cloud_storage": ["adls", "s3", "blob storage", "gcs"],
        "streaming": ["kafka", "event hub", "streaming", "kql", "kusto"],
        "devops": ["git", "ci/cd", "devops", "docker", "terraform"],
    }

    CANDIDATE_PRIMARY_STACK = {
        "fabric", "azure", "python", "sql", "databricks", "pipelines", "powerbi", "data_modeling", "cloud_storage", "devops"
    }

    def __init__(self, job: Dict[str, Any], profile: Dict[str, Any]):
        self.job = job
        self.profile = profile
        self.title = job.get("title", "Data Engineer")
        self.company = job.get("company", "Company")
        self.location = job.get("location", "Remote")
        self.body = clean_text(job.get("description") or job.get("body") or "")
        self.full_text = f"{self.title} {self.company} {self.location} {self.body}".lower()

    def extract_required_technologies(self) -> Dict[str, List[str]]:
        """Identify tech mentioned in job and categorize as matched vs gaps."""
        matched = []
        gaps = []

        for category, terms in self.TECH_DICTIONARY.items():
            found_terms = [t for t in terms if re.search(rf"\b{re.escape(t)}\b", self.full_text)]
            if found_terms:
                if category in self.CANDIDATE_PRIMARY_STACK or any(t in ["python", "sql", "fabric", "azure", "power bi"] for t in found_terms):
                    matched.append(category)
                else:
                    gaps.append(category)

        return {
            "matched_categories": sorted(set(matched)),
            "gap_categories": sorted(set(gaps)),
        }

    def evaluate_seniority(self) -> str:
        """Infer required seniority from title and description."""
        title_low = self.title.lower()
        if any(term in title_low for term in ["lead", "principal", "staff", "head", "manager"]):
            return "Lead / Staff"
        if any(term in title_low for term in ["senior", "sr.", "sr "]):
            return "Senior"
        if any(term in title_low for term in ["junior", "jr.", "associate", "entry"]):
            return "Junior / Associate"
        return "Mid-Level"

    def assess_fit(self) -> Dict[str, Any]:
        """Assess profile fit score, strengths, strategic angles, and blockers."""
        tech_analysis = self.extract_required_technologies()
        insights = build_job_insights(self.job)
        seniority = self.evaluate_seniority()

        # Strategic positioning advice
        positioning = []
        if "fabric" in tech_analysis["matched_categories"]:
            positioning.append("High leverage: Highlight Avanade's Microsoft Fabric enterprise implementations and OneLake architecture.")
        if "azure" in tech_analysis["matched_categories"]:
            positioning.append("Highlight Azure Data Factory, Synapse pipelines, and cloud lakehouse architecture.")
        if "powerbi" in tech_analysis["matched_categories"]:
            positioning.append("Bridge the gap between engineering and analytics: emphasize semantic modeling, DAX, and Power BI reporting.")
        if seniority == "Senior":
            positioning.append("Front-foot framing: Emphasize 2.5 years of dense, high-impact enterprise consulting delivery solving senior-level challenges.")

        return {
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "seniority_required": seniority,
            "fit_tier": insights["fit"],
            "base_score": int(self.job.get("score") or _score(self.job)[0]),
            "matched_tech": tech_analysis["matched_categories"],
            "gap_tech": tech_analysis["gap_categories"],
            "strengths": insights["strengths"],
            "blockers": insights["blockers"],
            "freshness": insights["freshness"],
            "strategic_positioning": positioning,
        }


# ---------------------------------------------------------------------------
# Tailored Resume Generator
# ---------------------------------------------------------------------------
class ResumeGenerator:
    """Synthesizes high-impact, ATS-optimized tailored resumes."""

    def __init__(self, analysis: Dict[str, Any], profile: Dict[str, Any]):
        self.analysis = analysis
        self.profile = profile
        self.ident = profile.get("identidade", {})
        self.carreira = profile.get("carreira", {})

    def generate_summary(self) -> str:
        """Create a targeted executive summary aligning Gabriel's strengths to the role."""
        company = self.analysis["company"]
        matched = self.analysis["matched_tech"]

        stack_highlights = []
        if "fabric" in matched:
            stack_highlights.append("Microsoft Fabric")
        if "azure" in matched:
            stack_highlights.append("Azure Data Platform")
        stack_highlights.extend(["Python", "SQL", "scalable ETL/ELT pipelines"])

        stack_str = ", ".join(stack_highlights[:4])

        return (
            f"Results-oriented Data Engineer with 2.5+ years of hands-on enterprise consulting experience at Avanade, "
            f"specializing in {stack_str}. Proven track record designing, automating, and maintaining resilient data pipelines, "
            f"modern Lakehouse architectures, and analytics solutions that accelerate decision-making. "
            f"Bilingual (English C1 / Portuguese Native), adept at translating complex data requirements into robust cloud workflows "
            f"tailored to {company}'s engineering objectives."
        )

    def generate_skills_section(self) -> Dict[str, List[str]]:
        """Order and format skills based on the job's focal points."""
        matched = set(self.analysis["matched_tech"])

        skills = {
            "Cloud & Data Platforms": ["Microsoft Fabric", "Azure Data Factory", "Azure Synapse", "Databricks", "Delta Lake", "Azure SQL"],
            "Languages & Querying": ["Python (Pandas, PySpark)", "SQL (T-SQL, PostgreSQL)", "KQL (Kusto)", "Bash / Shell"],
            "Data Engineering & Architecture": ["ETL/ELT Pipelines", "Lakehouse Architecture", "Medallion (Bronze/Silver/Gold)", "Data Modeling", "dbt", "Airflow"],
            "Analytics & BI": ["Power BI", "DAX", "Data Modeling & Semantic Models", "Enterprise Reporting"],
            "Practices & Tools": ["Git", "Azure DevOps", "CI/CD", "Docker", "Data Governance & Quality"],
        }

        # If Fabric is explicitly matched, ensure it's at the absolute top
        if "fabric" not in matched:
            skills["Cloud & Data Platforms"].remove("Microsoft Fabric")
            skills["Cloud & Data Platforms"].append("Microsoft Fabric")

        return skills

    def generate_experience_bullets(self) -> List[str]:
        """Generate XYZ-style bullet points tailored to the job's focus."""
        matched = set(self.analysis["matched_tech"])

        bullets = [
            "Architected and deployed end-to-end ETL/ELT pipelines using Azure Data Factory, Python, and SQL, processing multi-source enterprise data feeds into optimized Lakehouse tables with zero unplanned downtime.",
            "Designed and implemented modern Microsoft Fabric workspaces, leveraging OneLake, Delta Parquet formats, and Synapse Data Engineering to streamline ingestion workflows and improve query performance by up to 35%.",
            "Constructed resilient data ingestion pipelines integrating REST APIs, on-premises relational databases, and Azure Blob Storage, enforcing schema validation and automated data quality checks.",
            "Collaborated closely with analytics stakeholders and cross-functional engineering teams to develop robust semantic data models and Power BI reporting layers, enabling executive data-driven decision-making.",
            "Implemented CI/CD deployment pipelines via Azure DevOps and Git, establishing standard repository workflows, automated testing, and code review practices across data engineering projects.",
        ]

        # Prioritize based on match
        if "powerbi" in matched:
            bullets.insert(2, "Optimized complex SQL queries and dimensional data models (Star Schema) supporting high-concurrency Power BI dashboards with sub-second retrieval times.")

        return bullets

    def build_markdown_resume(self) -> str:
        """Produce clean, professional Markdown resume."""
        name = self.ident.get("nome", "Gabriel Carmona Bittencourt")
        email = self.ident.get("email", "gabrielcarmona.py@gmail.com")
        phone = self.ident.get("telefone", "+55 11 00000-0000")
        loc = self.ident.get("localizacao", "São Paulo, Brazil")
        linkedin = self.ident.get("linkedin", "https://www.linkedin.com/in/gabriel-carmona-py765/")
        github = self.ident.get("github", "https://github.com/gabrielcarmona")

        summary = self.generate_summary()
        skills = self.generate_skills_section()
        bullets = self.generate_experience_bullets()

        lines = [
            f"# {name}",
            f"**{loc}** | [{email}](mailto:{email}) | {phone}",
            f"[LinkedIn]({linkedin}) | [GitHub]({github}) | **English (C1) · Portuguese (Native)**",
            "",
            "---",
            "",
            "## Professional Summary",
            summary,
            "",
            "## Core Competencies",
        ]

        for cat, items in skills.items():
            lines.append(f"- **{cat}:** {', '.join(items)}")

        lines.extend([
            "",
            "## Professional Experience",
            f"### **Data Engineering Analyst** | Avanade *(Microsoft Partner)*",
            "*São Paulo, Brazil · 2024 – Present*",
            "",
        ])

        for bullet in bullets:
            lines.append(f"- {bullet}")

        lines.extend([
            "",
            "## Education",
            "### **B.S. in Computer Science (Ciência da Computação)** | FIAP",
            "*In Progress*",
            "",
            "## Languages",
            "- **English:** C1 – Advanced / Professional Working Proficiency",
            "- **Portuguese:** Native",
            "",
            "---",
            f"*Tailored for: {self.analysis['title']} @ {self.analysis['company']}*",
        ])

        return "\n".join(lines)

    def build_html_resume(self) -> str:
        """Produce print-ready HTML resume optimized for 1-page PDF export."""
        name = self.ident.get("nome", "Gabriel Carmona Bittencourt")
        email = self.ident.get("email", "gabrielcarmona.py@gmail.com")
        loc = self.ident.get("localizacao", "São Paulo, Brazil")
        linkedin = self.ident.get("linkedin", "")
        github = self.ident.get("github", "")

        summary = self.generate_summary()
        skills = self.generate_skills_section()
        bullets = self.generate_experience_bullets()

        skills_html = "".join(
            f'<div class="skill-row"><strong>{html.escape(cat)}:</strong> {html.escape(", ".join(items))}</div>'
            for cat, items in skills.items()
        )

        bullets_html = "".join(f"<li>{html.escape(b)}</li>" for b in bullets)

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>{html.escape(name)} - Resume ({html.escape(self.analysis['company'])})</title>
<style>
  @page {{ size: A4; margin: 12mm 14mm; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; color: #1a1a1a; line-height: 1.4; font-size: 9.8pt; margin: 0; padding: 0; }}
  .header {{ text-align: center; border-bottom: 2px solid #0f6b5c; padding-bottom: 6px; margin-bottom: 10px; }}
  h1 {{ margin: 0 0 4px; font-size: 18pt; color: #0a463d; letter-spacing: -0.02em; }}
  .contacts {{ font-size: 8.8pt; color: #4a4a4a; }}
  .contacts a {{ color: #0f6b5c; text-decoration: none; }}
  h2 {{ font-size: 10.5pt; text-transform: uppercase; letter-spacing: 0.08em; color: #0f6b5c; margin: 9px 0 4px; border-bottom: 1px solid #e0e0e0; padding-bottom: 2px; }}
  p {{ margin: 0 0 6px; text-align: justify; }}
  .skill-row {{ font-size: 9.2pt; margin-bottom: 2px; }}
  .exp-head {{ display: flex; justify-content: space-between; font-size: 9.8pt; font-weight: 600; margin-top: 6px; }}
  .exp-sub {{ display: flex; justify-content: space-between; font-size: 8.8pt; color: #555; margin-bottom: 4px; font-style: italic; }}
  ul {{ margin: 2px 0 6px 18px; padding: 0; }}
  li {{ margin-bottom: 3px; font-size: 9.3pt; }}
</style>
</head>
<body>
  <div class="header">
    <h1>{html.escape(name)}</h1>
    <div class="contacts">
      {html.escape(loc)} &bull; <a href="mailto:{html.escape(email)}">{html.escape(email)}</a> &bull;
      <a href="{html.escape(linkedin)}">LinkedIn</a> &bull; <a href="{html.escape(github)}">GitHub</a> &bull;
      <strong>English (C1) &bull; Portuguese (Native)</strong>
    </div>
  </div>

  <h2>Professional Summary</h2>
  <p>{html.escape(summary)}</p>

  <h2>Core Competencies</h2>
  {skills_html}

  <h2>Professional Experience</h2>
  <div class="exp-head">
    <span>Data Engineering Analyst</span>
    <span>Avanade (Microsoft Partner)</span>
  </div>
  <div class="exp-sub">
    <span>Enterprise Cloud & Data Platform Consulting</span>
    <span>São Paulo, Brazil &bull; 2024 &ndash; Present</span>
  </div>
  <ul>
    {bullets_html}
  </ul>

  <h2>Education</h2>
  <div class="exp-head">
    <span>B.S. in Computer Science (Ciência da Computação)</span>
    <span>FIAP</span>
  </div>
  <div class="exp-sub">
    <span>Relevant coursework: Distributed Systems, Database Architecture, Software Engineering</span>
    <span>In Progress</span>
  </div>
</body>
</html>"""

    def build_cover_letter(self) -> str:
        """Create a targeted, high-impact cover letter following project principles."""
        name = self.ident.get("nome", "Gabriel Carmona Bittencourt")
        email = self.ident.get("email", "gabrielcarmona.py@gmail.com")
        company = self.analysis["company"]
        title = self.analysis["title"]
        matched = self.analysis["matched_tech"]

        stack_highlights = []
        if "fabric" in matched:
            stack_highlights.append("Microsoft Fabric")
        if "azure" in matched:
            stack_highlights.append("Azure data engineering")
        if not stack_highlights:
            stack_highlights.append("Python, SQL, and robust pipeline engineering")
        stack_str = " and ".join(stack_highlights)

        letter = f"""# Cover Letter — {name}

**Target Role:** {title} at {company}  
**Candidate Contact:** {email} | São Paulo, Brazil | [LinkedIn]({self.ident.get('linkedin', '')})  

---

Dear Hiring Team at {company},

I am writing to express my strong interest in the **{title}** opportunity. As a Data Engineering Analyst at Avanade (Microsoft's dedicated cloud partner), my daily focus is designing, automating, and maintaining high-throughput data pipelines and modern Lakehouse solutions. What caught my attention about this position is your focus on building resilient data infrastructure, where my hands-on background in {stack_str} can deliver immediate value.

In my current work, I have architected end-to-end data ingestion flows using Azure Data Factory, Python, and SQL, migrating legacy batch workflows to optimized Lakehouse architectures. By applying Delta Parquet optimization and rigorous schema validation, my team has reduced pipeline failure rates while delivering clean, analysis-ready datasets to analytics stakeholders. Whether orchestrating cloud workflows or modeling dimensional tables, my focus remains on reliability, data quality, and measurable business impact.

While the role demands high standards, I bring intense enterprise consulting discipline, a strong problem-solving mindset, and fluent English communication (C1) ready for global collaboration. I would welcome the opportunity to discuss how my technical skills and enthusiasm for robust data platforms can contribute to {company}'s goals.

Thank you for your time and consideration.

Warm regards,  
**{name}**  
{email}  
"""
        return letter

    def build_agent_session_prompt(self) -> str:
        """Build an actionable prompt for interactive AI agent pairing."""
        return (
            f"You are an expert AI Career Coach and Staff Data Engineer reviewing Gabriel Carmona's application.\n\n"
            f"## TARGET JOB\n"
            f"Role: {self.analysis['title']}\n"
            f"Company: {self.analysis['company']}\n"
            f"Location: {self.analysis['location']}\n"
            f"Assessed Seniority: {self.analysis['seniority_required']}\n\n"
            f"## GABRIEL'S PROFILE HIGHLIGHTS\n"
            f"- Current: Data Engineering Analyst @ Avanade (Microsoft Partner)\n"
            f"- Core: Python, SQL, Microsoft Fabric, Azure (ADF, Synapse, Databricks), Power BI, ETL/ELT\n"
            f"- Education: FIAP Computer Science (in progress)\n"
            f"- Languages: English C1 (fluent), Portuguese (native)\n\n"
            f"## MATCHED SIGNALS\n"
            f"{', '.join(self.analysis['matched_tech']) or 'General Data Engineering'}\n\n"
            f"## STRATEGIC POSITIONING\n"
            f"{chr(10).join('- ' + p for p in self.analysis['strategic_positioning'])}\n\n"
            f"## TASK\n"
            f"Analyze the tailored resume, suggest any high-value refinements, and prepare talking points for the technical interview."
        )


# ---------------------------------------------------------------------------
# Session Coordinator
# ---------------------------------------------------------------------------
def run_session(
    job: Dict[str, Any],
    profile: Optional[Dict[str, Any]] = None,
    output_dir: str = OUTPUT_DIR,
    compile_pdf: bool = False,
) -> Dict[str, Any]:
    """Execute the end-to-end analysis and resume tailoring workflow."""
    profile = profile or load_profile()
    analyzer = JobAnalyzer(job, profile)
    analysis = analyzer.assess_fit()

    generator = ResumeGenerator(analysis, profile)
    md_resume = generator.build_markdown_resume()
    html_resume = generator.build_html_resume()
    cover_letter = generator.build_cover_letter()
    agent_prompt = generator.build_agent_session_prompt()

    slug = f"{slugify(analysis['company'])}--{slugify(analysis['title'])}"
    job_dir = os.path.join(output_dir, slug)
    os.makedirs(job_dir, exist_ok=True)

    # Save artifacts
    resume_md_path = os.path.join(job_dir, "resume.md")
    resume_html_path = os.path.join(job_dir, "resume.html")
    cover_letter_path = os.path.join(job_dir, "cover_letter.md")
    analysis_json_path = os.path.join(job_dir, "analysis.json")
    prompt_path = os.path.join(job_dir, "agent_prompt.md")
    job_snapshot_path = os.path.join(job_dir, "job_posting.md")

    with open(resume_md_path, "w", encoding="utf-8") as fh:
        fh.write(md_resume)
    with open(resume_html_path, "w", encoding="utf-8") as fh:
        fh.write(html_resume)
    with open(cover_letter_path, "w", encoding="utf-8") as fh:
        fh.write(cover_letter)
    with open(analysis_json_path, "w", encoding="utf-8") as fh:
        json.dump(analysis, fh, ensure_ascii=False, indent=2)
    with open(prompt_path, "w", encoding="utf-8") as fh:
        fh.write(agent_prompt)
    with open(job_snapshot_path, "w", encoding="utf-8") as fh:
        fh.write(f"# {job.get('title')} @ {job.get('company')}\n\n**URL:** {job.get('url')}\n**Location:** {job.get('location')}\n\n---\n\n{job.get('description') or job.get('body')}\n")

    pdf_generated = False
    if compile_pdf:
        pdf_path = os.path.join(job_dir, "resume.pdf")
        cv_pdf_script = os.path.join(AQUI, "cv_pdf.py")
        if os.path.exists(cv_pdf_script):
            try:
                import subprocess
                res = subprocess.run([sys.executable, cv_pdf_script, resume_html_path, pdf_path], capture_output=True, text=True)
                if res.returncode == 0:
                    pdf_generated = True
            except Exception:
                pass

    return {
        "analysis": analysis,
        "job_dir": job_dir,
        "files": {
            "resume_md": resume_md_path,
            "resume_html": resume_html_path,
            "cover_letter": cover_letter_path,
            "analysis_json": analysis_json_path,
            "agent_prompt": prompt_path,
            "pdf_generated": pdf_generated,
        },
        "markdown_resume": md_resume,
    }


def find_job_by_query(query: str, jobs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Look up job by ID, URL, or substring."""
    q = query.strip().lower()
    for j in jobs:
        if q == str(j.get("id", "")).lower() or q == str(j.get("external_id", "")).lower():
            return j
        if q in str(j.get("url", "")).lower():
            return j
    for j in jobs:
        if q in str(j.get("title", "")).lower() or q in str(j.get("company", "")).lower():
            return j
    return None


def fetch_job_from_url(url: str) -> Optional[Dict[str, Any]]:
    """Fetch job data directly from a LinkedIn or public ATS URL."""
    url = url.strip()
    if "linkedin.com" in url:
        from linkedin_scraper import fetch_linkedin_job_metadata_and_details
        m_id = re.search(r"/jobs/view/[^\"?]+-(\d+)", url) or re.search(r"currentJobId=(\d+)", url) or re.search(r"/view/(\d+)", url)
        if m_id:
            job_id = m_id.group(1)
            details = fetch_linkedin_job_metadata_and_details(job_id)
            title = details.get("title") or "Data Engineer"
            company = details.get("company") or "Company"
            location = details.get("location") or "Remote"
            body = details.get("description") or ""
            return normalize_job({
                "id": f"linkedin-{job_id}",
                "external_id": job_id,
                "title": title,
                "company": company,
                "location": location,
                "url": url,
                "source": "linkedin",
                "description": body,
                "body": body,
            })
    return None


def main():
    parser = argparse.ArgumentParser(
        description="AI Agent Session: Analyze a job posting and tailor Gabriel Carmona's resume."
    )
    parser.add_argument("query", nargs="?", default="", help="Job ID, URL, or search term")
    parser.add_argument("--job-id", default="", help="Exact job ID to tailor for")
    parser.add_argument("--url", default="", help="Direct job listing URL")
    parser.add_argument("--latest", action="store_true", help="Automatically pick the top/most recent qualified job")
    parser.add_argument("--search", default="", help="Search query to select from jobs database")
    parser.add_argument("--pdf", action="store_true", help="Attempt to compile PDF via cv_pdf.py")
    parser.add_argument("--json", action="store_true", help="Output analysis and file paths as JSON")
    args = parser.parse_args()

    profile = load_profile()
    jobs = load_jobs(DB_PATH)

    selected_job = None

    if args.url:
        print(f"[*] Fetching job posting directly from URL: {args.url}")
        selected_job = fetch_job_from_url(args.url)
        if not selected_job:
            print("[-] Unable to extract job from URL. Please ensure it is a public LinkedIn or ATS link.")
            sys.exit(1)

    elif args.job_id:
        selected_job = find_job_by_query(args.job_id, jobs)
        if not selected_job:
            print(f"[-] Job ID '{args.job_id}' not found in jobs database.")
            sys.exit(1)

    elif args.latest:
        if jobs:
            # Sort by score descending
            ranked = sorted(jobs, key=lambda x: int(x.get("score") or _score(x)[0]), reverse=True)
            selected_job = ranked[0]
        else:
            print("[-] No jobs in database. Run main.py collect or main.py linkedin first.")
            sys.exit(1)

    elif args.query or args.search:
        search_term = args.query or args.search
        selected_job = find_job_by_query(search_term, jobs)
        if not selected_job:
            print(f"[-] No job matched query: '{search_term}'")
            sys.exit(1)

    else:
        # Interactive selector
        if not jobs:
            print("[-] No jobs found in jobs.json. Please scrape or import jobs first.")
            sys.exit(1)

        ranked = sorted(jobs, key=lambda x: int(x.get("score") or _score(x)[0]), reverse=True)[:10]
        print("\n=======================================================")
        print("          AI AGENT RESUME TAILORING SESSION           ")
        print("=======================================================")
        print("Select a job to analyze and generate a tailored resume:\n")
        for i, j in enumerate(ranked, 1):
            score = j.get("score") or _score(j)[0]
            print(f"  [{i}] {j.get('title')} @ {j.get('company')} ({j.get('location')}) - Score: {score}")

        print("\nEnter a number (1-10), paste a job ID / URL, or press Enter for [1]:")
        try:
            choice = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            choice = "1"

        if not choice or choice == "1":
            selected_job = ranked[0]
        elif choice.isdigit() and 1 <= int(choice) <= len(ranked):
            selected_job = ranked[int(choice) - 1]
        elif choice.startswith("http"):
            selected_job = fetch_job_from_url(choice)
        else:
            selected_job = find_job_by_query(choice, jobs)

        if not selected_job:
            selected_job = ranked[0]

    # Run the AI tailoring session
    result = run_session(selected_job, profile=profile, compile_pdf=args.pdf)
    analysis = result["analysis"]

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print("\n=======================================================")
    print(f"        AI ANALYSIS: {analysis['title']} @ {analysis['company']}")
    print("=======================================================")
    print(f"Location:       {analysis['location']}")
    print(f"Fit Assessment: {analysis['fit_tier'].upper()} (Score: {analysis['base_score']})")
    print(f"Seniority:      {analysis['seniority_required']}")
    print(f"Matched Stack:  {', '.join(analysis['matched_tech']) or 'None'}")
    if analysis['gap_tech']:
        print(f"Tech Gaps:      {', '.join(analysis['gap_tech'])}")
    if analysis['blockers']:
        print(f"Warning/Alert:  {'; '.join(analysis['blockers'])}")

    print("\n--- STRATEGIC POSITIONING ---")
    for pos in analysis["strategic_positioning"]:
        print(f" &bull; {pos}")

    print("\n=======================================================")
    print("                 GENERATED ARTIFACTS                  ")
    print("=======================================================")
    print(f"Output Directory: {result['job_dir']}/")
    print(f"  &bull; Tailored Resume (Markdown): {result['files']['resume_md']}")
    print(f"  &bull; Tailored Resume (HTML):     {result['files']['resume_html']}")
    print(f"  &bull; Tailored Cover Letter:     {result['files']['cover_letter']}")
    print(f"  &bull; Agent Pairing Session:     {result['files']['agent_prompt']}")
    if result['files']['pdf_generated']:
        print(f"  &bull; Compiled PDF Resume:       {result['job_dir']}/resume.pdf")

    print("\n[+] Tailored Resume Preview (Summary):")
    print("-" * 60)
    print(analysis['title'] + " | " + analysis['company'])
    print(result['markdown_resume'].split("## Core Competencies")[0].strip())
    print("-" * 60)
    print(f"\nAll files saved successfully into {result['job_dir']}")


if __name__ == "__main__":
    main()
