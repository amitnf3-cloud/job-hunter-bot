# Job Hunter Bot

A personal bot that scans a Telegram job-postings group plus the Greenhouse
and Comeet job-board APIs for Data Analyst/BI, Project Manager/Operations,
and SOC Analyst/Cyber Threat Intelligence roles in Israel, scores them
against your resumes using the Claude API, and emails a daily digest of
jobs scoring 6+ - no duplicates.

(Originally used SerpApi's Google Jobs API, but Google Jobs had no usable
coverage for Israel - see git history for that path if curious.)

## Project structure

```
job-hunter-bot/
├── config/
│   └── config.yaml                    # tracks, keywords, scoring, email, Telegram settings
├── resumes/
│   ├── data_analyst_resume.txt        # redacted placeholder (tracked) - shows the expected format only
│   ├── project_manager_resume.txt     # redacted placeholder (tracked) - shows the expected format only
│   ├── soc_analyst_resume.txt         # redacted placeholder (tracked) - shows the expected format only
│   ├── data_analyst_resume.local.txt  # your REAL Data Analyst/BI resume (gitignored, not tracked)
│   ├── project_manager_resume.local.txt # your REAL PM/Operations resume (gitignored, not tracked)
│   └── soc_analyst_resume.local.txt   # your REAL SOC Analyst/CTI resume (gitignored, not tracked)
├── data/
│   ├── seen_jobs.json                 # record of already-seen jobs (job_id -> date)
│   └── last_run.json                  # last successful run's completion time (drives the dynamic Telegram lookback - see run_state.py)
├── scripts/
│   ├── generate_telegram_session.py   # ONE-TIME LOCAL SETUP - generates a Telethon session string
│   ├── fetch_telegram_messages.py     # connects via Telethon, fetches recent messages
│   ├── filter_messages.py             # track/location keyword filtering
│   ├── fetch_job_description.py       # fetches the real career-page URL + extracts text (Workday-aware)
│   ├── score_job.py                   # Claude API scoring (1-10 + reason)
│   ├── seen_jobs.py                   # duplicate tracking (link-based, cross-source), 60-day pruning
│   ├── run_state.py                   # tracks last run time, widens the Telegram lookback to cover late/irregular scheduled runs
│   ├── send_email.py                  # HTML digest builder + Gmail SMTP sender
│   ├── run_daily_pipeline.py          # the full daily pipeline (entry point)
│   └── test_filter_on_real_messages.py, test_fetch_job_description.py
│                                       # read-only diagnostics for tuning filters/fetch against real data
├── .github/workflows/
│   └── daily-job-search.yml           # runs the pipeline every 24 hours
├── .env.example                       # template for local secrets
└── .gitignore
```

## How it works

1. `run_daily_pipeline.py` connects to Telegram (via Telethon, logged in as
   your account - see `generate_telegram_session.py`) and fetches messages
   from the configured group within the last N hours, where N is
   `telegram.hours_lookback` widened to cover the actual gap since the
   last successful run (`run_state.py`) - the scheduled workflow does not
   reliably fire ~24h apart, so a fixed window would silently miss
   messages posted during a longer gap.
2. Each message is filtered by track keywords and location (`filter_messages.py`).
3. For each match, the real career-page link is extracted and fetched for
   the full job description, with a Workday-specific path and a fallback to
   the raw Telegram text if the fetch fails or returns too little content
   (`fetch_job_description.py`).
4. Each job is scored 1-10 against the matching resume via Claude
   (`score_job.py`), skipping anything already in `data/seen_jobs.json` -
   deduped by a canonical key derived from the job's own link (utm_*
   tracking params stripped), shared across Telegram/Greenhouse/Comeet, so
   the same real posting found two different ways isn't sent twice
   (`seen_jobs.py`).
5. An HTML digest of jobs scoring 6+ is emailed via Gmail SMTP
   (`send_email.py`), and `data/seen_jobs.json` / `data/last_run.json` are
   updated and committed back by the GitHub Actions workflow.

## Secrets

Copy `.env.example` to `.env` and fill in your API keys/app password/Telegram
credentials for local testing. In GitHub Actions, the same names are set as
repository secrets instead (nothing gets committed).

For local runs, put your real resume text directly in
`resumes/data_analyst_resume.local.txt`,
`resumes/project_manager_resume.local.txt`, and
`resumes/soc_analyst_resume.local.txt` (gitignored - never committed).
The tracked `resumes/*.txt` files are redacted placeholders kept only to
show the expected format.

For the GitHub Actions daily run, your real resume text also needs to exist
as three repository secrets - `DATA_ANALYST_RESUME`, `PROJECT_MANAGER_RESUME`,
and `CYBER_RESUME` (full resume text as the secret value) - which the
workflow writes to the same `*.local.txt` paths at the start of each run.
