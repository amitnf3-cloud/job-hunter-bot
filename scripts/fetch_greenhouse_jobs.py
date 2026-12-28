#!/usr/bin/env python3
"""Fetch job postings from Greenhouse's public Job Board API - a second
job source alongside Telegram (plus Comeet - see fetch_comeet_jobs.py),
feeding the same score_job()/dedup/email pipeline for one combined daily
digest. (JobNet was dropped as a source - see run_daily_pipeline.py.)

Covers the 7 companies confirmed (via manual research) to use Greenhouse.
Uses the documented, unauthenticated Job Board API
(https://developers.greenhouse.io/job-board.html) rather than scraping -
one GET per company with `content=true` returns every open job's full
HTML description in a single call, no per-job requests needed.
"""

import requests

from fetch_job_description import extract_visible_text, MAX_DESCRIPTION_LENGTH
from filter_messages import matching_tracks
from seen_jobs import canonical_job_id

API_BASE = "https://boards-api.greenhouse.io/v1/boards"
USER_AGENT = "Mozilla/5.0 (compatible; JobHunterBot/1.0)"
REQUEST_TIMEOUT_SECONDS = 10

# (display name, Greenhouse board token) - tokens confirmed by finding each
# company's real job-boards.greenhouse.io / boards.greenhouse.io URLs.
COMPANIES = [
    ("Wiz", "wizinc"),
    ("Riskified", "riskified"),
    ("Taboola", "taboola"),
    ("Armis", "armissecurity"),
    ("MyHeritage", "MyHeritage"),
    ("JFrog", "jfrog"),
    ("Payoneer", "payoneer"),
]


def fetch_company_jobs(token, timeout=REQUEST_TIMEOUT_SECONDS):
    """Return the raw job list (with full HTML content) for one company's
    Greenhouse board, or an empty list if the token is wrong, the board is
    empty, or the request fails."""
    url = f"{API_BASE}/{token}/jobs?content=true"
    try:
        response = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
    except requests.RequestException:
        return []
    return response.json().get("jobs", [])


def build_job_dict(title, company_name, location, description, link):
    """Shaped identically to Telegram's/JobNet's build_job_dict() output,
    so all sources feed the same score_job() call and email rendering."""
    return {
        "title": title,
        "company_name": company_name,
        "location": location,
        "company_description": None,
        "description": description,
        "link": link,
    }


def get_job_id(link, track):
    """Shared link-based dedup key (seen_jobs.canonical_job_id) - the same
    real posting can also surface via a Telegram-shared link to this exact
    page, so keying by the job's own Greenhouse-assigned id would let it
    get sent twice under two different keys."""
    return canonical_job_id(link, track["id"])


def _location_is_relevant(location, location_keywords, location_exclude_keywords):
    """Stricter than filter_messages.matches_location(): Telegram/JobNet are
    Israel-only sources, so an unstated/ambiguous location there safely
    defaults to include. Greenhouse boards are global company-wide
    listings with a clean, structured location field per job (unlike
    Telegram's free text) - confirmed via a live test run that the
    permissive default let through obviously-foreign postings (Singapore,
    Seoul, Lisbon, Mexico City, Kyiv, Shanghai...) because our exclude
    list can't enumerate every non-Israel country. So here, ambiguous
    defaults to EXCLUDE unless the location explicitly says Israel.
    """
    lowered = (location or "").lower()
    if any(keyword.lower() in lowered for keyword in location_keywords):
        return True
    if any(keyword.lower() in lowered for keyword in location_exclude_keywords):
        return False
    return "israel" in lowered or "ישראל" in lowered


def fetch_greenhouse_jobs(config, seen=None):
    """Return a list of (job_id, job, track) tuples for Greenhouse postings
    matching a track's keywords and the (stricter, Israel-only) location
    filter. Postings whose job_id is already in `seen` are skipped before
    scoring."""
    seen = seen or {}
    location_keywords = config["telegram"]["location_keywords"]
    location_exclude_keywords = config["telegram"]["location_exclude_keywords"]
    tracks = config["tracks"]

    matched = []
    for company_name, token in COMPANIES:
        for job in fetch_company_jobs(token):
            title = job.get("title", "")
            location = (job.get("location") or {}).get("name") or "N/A"
            link = job.get("absolute_url", "")
            raw_content = job.get("content", "")
            description = extract_visible_text(raw_content)[:MAX_DESCRIPTION_LENGTH] if raw_content else title

            if not _location_is_relevant(location, location_keywords, location_exclude_keywords):
                continue

            text_for_track_matching = f"{title} {description}"
            for track in matching_tracks(text_for_track_matching, tracks):
                job_id = get_job_id(link, track)
                if job_id in seen:
                    continue
                job_dict = build_job_dict(title, company_name, location, description, link)
                matched.append((job_id, job_dict, track))
    return matched
