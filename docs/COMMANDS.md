# Command reference

This document is the command-line reference for `vagas-scanner`.
Run commands from the project directory:

```bash
cd /home/gabrielcarmonapy/Desktop/jobs_scanner/vagas-scanner
```

## Setup

The project requires Python 3 and the packages listed in
[`requirements.txt`](../requirements.txt):

```bash
python3 -m pip install -r requirements.txt
```

The main local data files are:

- `jobs.json`: normalized job records used by search.
- `qualified_jobs.json`: promising, eligible jobs saved by search.
- `companies.txt`: one company name per line for collection.

## Recommended workflow

### 1. Collect jobs

Collect jobs for companies in a file:

```bash
python3 main.py collect --companies companies.txt
```

Or provide companies directly. Repeat `--company` for multiple companies:

```bash
python3 main.py collect \
  --company "Databricks" \
  --company "Microsoft"
```

Choose another output file with `--output`:

```bash
python3 main.py collect --companies companies.txt --output imports/jobs.json
```

The collector probes public Greenhouse, Lever, Ashby, Recruitee,
SmartRecruiters, Workable, and Personio endpoints. It does not submit
applications.

### 2. Collect from LinkedIn (Health Rules Compliant)

Collect active public LinkedIn jobs enforcing 14-day freshness, location eligibility, role relevancy, and blocker filtering:

```bash
python3 main.py linkedin --keyword "data engineer" --location "Brazil" --limit 20
python3 main.py linkedin --keyword "fabric" --location "Europe" --remote
python3 main.py linkedin --companies companies.txt --keyword "data engineer"
```

Useful options:

| Option | Description |
| --- | --- |
| `--keyword TEXT` | Search query / title (default: `data engineer`). |
| `--location TEXT` | Location filter (default: `Brazil`). |
| `--remote` | Restrict search strictly to remote jobs. |
| `--limit N` | Maximum number of health-compliant jobs to collect (default: `15`). |
| `--max-age-days N` | Freshness health rule limit (default: `14`). |
| `--company NAME` | Repeatable flag to target specific companies. |
| `--companies FILE` | Path to text file containing target companies. |
| `--output PATH` | Where to save results (default: `jobs.json`). |
| `--no-save` | Print collected jobs without modifying storage. |
| `--json` | Output collected jobs as formatted JSON. |

### 3. AI Agent Resume Tailoring Session

Run an AI session to analyze any target job and generate a tailored, ATS-ready resume and cover letter:

```bash
# Automatically pick the highest-ranked qualified job
python3 main.py session --latest

# Analyze a direct LinkedIn or ATS URL
python3 main.py session --url "https://br.linkedin.com/jobs/view/4429540976"

# Specify a job ID or interactive selector
python3 main.py session --job-id "linkedin-4462084124"
python3 main.py session
```

Outputs are saved under `tailored_resumes/<company>--<title>/`:
- `resume.md`: ATS-optimized tailored resume
- `resume.html`: print-ready, 1-page PDF-optimized HTML resume
- `cover_letter.md`: custom narrative pitch
- `analysis.json`: structured skills matching and gap assessment
- `agent_prompt.md`: AI agent pairing prompt for further refinement

### 4. Search and rank

Search all available jobs:

```bash
python3 main.py --all
```

Search for a term and filter by market or location:

```bash
python3 main.py search "fabric" --market europe
python3 main.py search "data engineer" --location remote
```

Useful search options:

| Option | Description |
| --- | --- |
| `query` | Optional text to find in the title, description, location, or company. |
| `--all` | Search without a query. |
| `--location TEXT` | Keep jobs whose text contains `TEXT`. |
| `--market TEXT` | Filter by the normalized market, such as `Brazil`, `Canada`, or `Europe`. |
| `--max-results N` | Maximum number of results; default is `20`. |
| `--draft` | Show only draft jobs. |
| `--reposted` | Show only reposted jobs. |
| `--max-age-days N` | Trusted jobs must be no older than `N` days; default is `14`. |
| `--unsafe` | Disable trusted-source and freshness filtering. Use for legacy/manual data. |
| `--source-dir PATH` | Load additional JSON job files from `PATH`. |
| `--json` | Print ranked results and insights as JSON. |
| `--no-save` | Do not update `qualified_jobs.json`. |
| `--qualified-file PATH` | Save qualified jobs to a different path. |

For example, export a machine-readable shortlist without changing the
qualified-jobs file:

```bash
python3 main.py search --all --unsafe --json --no-save > shortlist.json
```

By default, search only accepts jobs from recognized job sources whose posting
date is between today and the configured age limit. Use `--unsafe` only when
reviewing manually imported or legacy records.

## Direct commands

The unified entry point is preferred, but the underlying scripts can be run
directly when needed.

### Search directly

```bash
python3 search_jobs.py "fabric"
python3 search_jobs.py --all
python3 search_jobs.py --draft
python3 search_jobs.py --reposted
```

`search_jobs.py` accepts the same search options listed above.

### Inspect an ATS or fetch a board

```bash
python3 ats.py detect "https://boards.greenhouse.io/example"
python3 ats.py fetch greenhouse example
python3 ats.py probe example
```

- `detect` identifies a supported ATS and slug from a careers URL.
- `fetch` downloads normalized jobs for one provider and slug.
- `probe` tries the supported providers with a slug.

### Discover companies and collect from a registry

Discover company boards from names:

```bash
python3 discover_companies.py nomes "SumUp" "Adyen" "Mollie"
python3 discover_companies.py arquivo candidatos.txt
```

Then collect from the generated company registry:

```bash
python3 bulk_collect.py
python3 bulk_collect.py --desde 460 --saida hoje.json --threads 6
```

This flow expects the registry file created by `discover_companies.py` (`empresas.json`).
The simpler `main.py collect` command is preferred for new workflows.

## Application tracking and review tools

These commands support the broader, manual application workflow. They operate
on the JSON/HTML files already produced by the project and are not required for
basic search.

### Track applications

```bash
python3 tracker.py add path/to/dossier
python3 tracker.py enviei APPLICATION_ID
python3 tracker.py enviei APPLICATION_ID --data 2026-09-14
python3 tracker.py status APPLICATION_ID entrevista "Technical interview scheduled"
python3 tracker.py lista
python3 tracker.py cobrar
python3 tracker.py html
```

### Generate or inspect the board

```bash
python3 board.py
python3 board.py --estado estado.json
python3 board.py --extrair board_publicado.html > estado.json
```

### Triage and re-evaluate jobs

```bash
python3 triage.py resultado.json --backend agent --modelo qwen3:8b
python3 triage.py resultado.json --prepare --limite 50
python3 triage.py resultado.json --merge
python3 reevaluate.py
```

### Generate a dossier or PDF

```bash
python3 application_dossier.py
python3 cv_pdf.py cv_da_vaga.html CV_Empresa.pdf --paginas 1
```

`cv_pdf.py` requires a locally available browser/PDF renderer. Review all
application answers manually; the project deliberately does not submit
applications automatically.

### Inspect one indexed vacancy

```bash
python3 skill/job.py THANX-04
```

The command fetches the vacancy from its ATS when possible and falls back to
the locally stored snapshot when the network is unavailable.

## Help

Each argparse-based command exposes its current options through `--help`:

```bash
python3 main.py --help
python3 main.py collect --help
python3 search_jobs.py --help
python3 collect_jobs.py --help
python3 triage.py --help
```
