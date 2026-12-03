# vagas-scanner

Lean Data Engineering job scanner and LinkedIn Easy Apply automation for Gabriel Carmona, focused on Microsoft Fabric, Azure, Python, SQL, and ETL/ELT roles in Brazil and Brazil-friendly international remote markets.

## Project Structure

- `../resumes/`: Your English and Portuguese (PT-BR) PDF resumes (`Gabriel_Carmona_CV_Data_Engineer_EN.pdf` and `Gabriel_Carmona_CV_Data_Engineer.pdf`).
- `profile.json`: Personal contact info, Avanade experience, languages (C1 English, Native Portuguese), and tech stack used by search scoring and Easy Apply forms.
- `companies.txt`: Target company list for ATS board collection.
- `jobs.json` / `qualified_jobs.json`: Local JSON job databases.
- `.linkedin_session/`: Persistent Chrome browser profile.
- `.env`: Optional local-only file (gitignored, `chmod 600`) storing `LINKEDIN_EMAIL` and `LINKEDIN_PASSWORD`.

## Core Modules

- `main.py`: Single CLI entry point (`collect`, `linkedin`, `search`, `health`, `auth`, `apply`, `copilot`).
- `linkedin_auth.py`: Saves LinkedIn credentials locally in `.env` (`chmod 600`), signs in via Playwright if `.linkedin_session/` expires, and pauses on 2FA/checkpoints for manual completion in Chrome.
- `collect_jobs.py` + `ats.py`: Collects public jobs from Greenhouse, Lever, Ashby, Recruitee, SmartRecruiters, Workable, and Personio.
- `linkedin_scraper.py`: Collects public LinkedIn jobs enforcing progressive 24h -> 3 days -> 7 days freshness and health rules.
- `search_jobs.py` + `remote_filter.py`: Ranks opportunities for Gabriel's profile and filters for Brazil-remote eligible roles (`--brazil-remote`).
- `health_checker.py`: 0–100% quality audit covering freshness, stack fit, content completeness, scam/ghost screening, and `--purge-f` cleanup.
- `linkedin_auto_apply.py` + `form_answers.py`: Hourly rate-limited LinkedIn Easy Apply runner (**1 PT-BR + 1 EN per hour**) that matches job language automatically to `../resumes/Gabriel_Carmona_CV_Data_Engineer.pdf` (PT-BR) and `../resumes/Gabriel_Carmona_CV_Data_Engineer_EN.pdf` (EN) (`--dry-run` default, `--auto` to submit).
- `linkedin_copilot.py`: Interactive Chrome Co-Pilot that auto-selects your PT-BR or EN PDF resume, pre-fills Easy Apply forms for manual review, or saves roles to your LinkedIn account.

## Quick Commands

Run from `/home/gabrielcarmonapy/Desktop/jobs_scanner` (or inside `vagas-scanner/`):

```bash
# Interactive menu
./run.sh

# Configure LinkedIn credentials locally (.env, chmod 600) & verify sign-in
./run.sh auth
./run.sh auth --check
./run.sh auth --test-login

# Collect jobs from ATS boards & LinkedIn
./run.sh collect --companies companies.txt
./run.sh linkedin --keyword "data engineer" --location "Brazil" --limit 20

# Search & filter for Brazil remote roles
./run.sh search "data engineer" --brazil-remote
./run.sh search "fabric" --market europe

# Audit job health & purge F-tier roles
./run.sh health --file qualified_jobs.json
./run.sh clean qualified_jobs.json

# LinkedIn Chrome Co-Pilot (review before submit) or Auto-Apply (1 PT-BR + 1 EN / hour)
./run.sh copilot --min-score 60
./run.sh apply --cycles 1 --dry-run
./run.sh apply --cycles 3 --auto

# Run unit tests
./run.sh test
```
