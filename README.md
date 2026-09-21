# vagas-scanner — personal job finder for Gabriel Carmona

This project was transformed into a personal job-finder for a Data Engineer profile.
It is designed for international opportunities in Brazil, the United States, Canada,
and Europe, with a focus on Microsoft Fabric, Azure, Python, SQL, ETL/ELT, and data
platform roles.

The goal is not to depend on one ATS or one API. Instead, the system stores job
metadata locally, tracks job lifecycle, and creates AI-ready context for resume tailoring.

## Core purpose

- collect jobs from any source you choose
- normalize the metadata into a consistent format
- rank jobs by fit for Gabriel's Data Engineer profile
- track lifecycle: fresh, stale, reposted, draft, rejected
- generate AI prompts to customize the resume for each role

## Data model

Jobs are stored as JSON records in `jobs.json`.
Each record includes:

- id
- title
- company
- location
- url
- source
- status
- reposted
- posted_at
- scraped_at
- description
- days_since_first_seen
- is_draft

## Search behavior

The project is intentionally metadata-first, not scraping-first.
It helps you:

- keep a 14-day lifecycle for opportunities
- identify reposted or stale jobs
- filter by market and role type
- focus on Fabric/Azure/ETL/Data Platform roles
- build AI prompts for tailored resumes

## Usage

Use `main.py` as the single entry point:

```bash
cd /home/gabrielcarmonapy/Desktop/jobs_scanner/vagas-scanner
python3 main.py --all
python3 main.py search "fabric" --market europe
python3 main.py collect --companies companies.txt
python3 main.py linkedin --keyword "data engineer" --location "Brazil" --limit 20
python3 main.py session --latest
python3 main.py session --url "https://br.linkedin.com/jobs/view/..."
```

The default search output is an actionable shortlist. For every result it shows
the fit level, score, matching strengths, missing signals to check, eligibility
blockers, posting freshness, salary signal (when present), and a recommended next
action. Every promising result without an eligibility blocker is also saved,
without duplicates, in `qualified_jobs.json`. Use `--no-save` to disable this,
or `--qualified-file PATH` to choose another file. Use JSON when piping results
into another tool:

```bash
python3 main.py search --all --unsafe --json > shortlist.json
```

The default command is search, so `python3 main.py --all` and
`python3 main.py search --all` are equivalent. The existing scripts remain
available for direct use.

For the complete command reference, including collection, ATS inspection,
tracking, triage, and dossier tools, see
[docs/COMMANDS.md](docs/COMMANDS.md).

For direct search usage:

```bash
cd /home/gabrielcarmonapy/Desktop/jobs_scanner/vagas-scanner
python3 search_jobs.py "fabric"
python3 search_jobs.py "azure" --location europe
python3 search_jobs.py "data engineer" --market europe
python3 search_jobs.py --all
python3 search_jobs.py --draft
python3 search_jobs.py --reposted
```

By default, search applies a safety filter: only jobs from recognized ATS/job APIs
are shown, and the `posted_at` date must be between today and 14 days ago. Adjust
the window with `--max-age-days N`, or use `--unsafe` only when reviewing legacy
or manually imported records that do not have trustworthy source/date metadata.

## Lifecycle rules

- Fresh: job seen within the last 14 days and not reposted
- Reposted: job has been seen again after being previously tracked
- Draft: still under review, not ready to apply
- Stale: over 14 days and no recent action

## LinkedIn scraper with health rules

Collect active LinkedIn jobs enforcing strict project health rules (14-day freshness window, location eligibility, blocker screening, non-data keyword filtering, and deduplication):

```bash
python3 main.py linkedin --keyword "data engineer" --location "Brazil" --limit 20
python3 main.py linkedin --keyword "fabric" --location "Europe" --remote
python3 main.py linkedin --companies companies.txt --keyword "data engineer"
```

## AI resume tailoring session

Run an interactive AI session (`main.py session` or `ai_session.py`) that deeply analyzes any job posting against Gabriel's profile, identifies tech matches and gaps, and synthesizes an ATS-optimized, high-impact tailored resume (Markdown & HTML), cover letter, and application insights:

```bash
# Pick the highest-fit job automatically
python3 main.py session --latest

# Analyze and tailor for a specific LinkedIn or ATS URL
python3 main.py session --url "https://br.linkedin.com/jobs/view/4429540976"

# Select from database by ID or interactive menu
python3 main.py session --job-id "linkedin-4462084124"
python3 main.py session
```

Artifacts are exported to `tailored_resumes/<company>--<role>/` containing:
- `resume.md`: ATS-optimized tailored resume
- `resume.html`: print-ready, 1-page PDF-optimized HTML resume
- `cover_letter.md`: custom narrative pitch
- `analysis.json`: structured skills matching and gap assessment
- `agent_prompt.md`: AI agent pairing prompt for further refinement

## Target profile

This project is aligned with a Data Engineer profile that includes:

- Python
- SQL
- Microsoft Fabric
- Azure
- Power BI
- ETL / ELT
- Data Pipelines
- Data Platform and governance
- international opportunities

## V0.1 collector with PostgreSQL

The collector can persist the same normalized records to PostgreSQL while
continuing to write `jobs.json` locally. This keeps raw job descriptions
available for later AI enrichment and makes repeated collections idempotent.

```bash
cd /home/gabrielcarmonapy/Desktop/jobs_scanner/vagas-scanner
createdb jobs_scanner
psql "$DATABASE_URL" -f schema.sql
pip install -r requirements.txt
python3 main.py collect \
  --companies companies.txt \
  --keyword "data engineer" \
  --location "São Paulo" \
  --postgres-url "$DATABASE_URL"
```

`DATABASE_URL` is optional. Without it, collection remains JSON-only as before.
The PostgreSQL table uses `(source, external_id)` for duplicate detection and
updates existing records when a later collection sees the same posting.

AI enrichment is intentionally a separate next step: it can read
`jobs.description` and write structured fields such as seniority, skills,
work mode, and employment type without coupling the collector to a model
runtime.

## License

MIT.
