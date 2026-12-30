#!/usr/bin/env python3
"""Daily pipeline: fetch recent Telegram messages, Greenhouse job-board
listings, and Comeet job-board listings, filter by track/location
keywords, fetch each matching job's real description (falling back to the
Telegram text when that fails), score against the matching resume, skip
jobs already seen, and email ONE combined digest of the rest - all sources
feed the same scoring/email pipeline rather than sending separate emails.

Replaces the earlier SerpApi/Google Jobs source, which had no usable
coverage for Israel.

JobNet was dropped as a source - see fetch_jobnet_positions.py (kept for
reference/possible future re-enable) - too few relevant postings to be
worth the noise in the digest.
"""

import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import anthropic
import yaml
from dotenv import load_dotenv
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

from fetch_telegram_messages import fetch_recent_messages
from filter_messages import filter_messages
from fetch_job_description import get_job_description
from fetch_greenhouse_jobs import fetch_greenhouse_jobs
from fetch_comeet_jobs import fetch_comeet_jobs
from score_job import score_job, ScoringTruncatedError
from seen_jobs import load_seen, save_seen, prune_old_entries, canonical_job_id
from run_state import load_last_run_at, save_last_run_at, compute_effective_lookback_hours
from send_email import build_email_html, send_email

load_dotenv()  # loads .env into the environment for local runs, if present

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config" / "config.yaml"


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_resume(resume_file):
    return (REPO_ROOT / resume_file).read_text(encoding="utf-8")


def build_job_dict(message, description, url, group):
    """Telegram messages aren't structured like SerpApi results - there's
    no separate title/company field, just free text plus whatever we could
    fetch. Use the message's first line as a human-readable headline and
    fall back to a link back to the Telegram post itself if no real URL
    was found. location/company_name/company_description start as
    placeholders and get overwritten with Claude's extraction in
    apply_extracted_fields(), if it found real values."""
    first_line = message.text.strip().splitlines()[0][:120]
    link = url or f"https://t.me/{group}/{message.id}"
    return {
        "title": first_line,
        "company_name": "N/A",
        "location": "Israel (via Telegram)",
        "company_description": None,
        "description": description,
        "link": link,
    }


def apply_extracted_fields(job, result):
    """Overwrite job's placeholder location/company_name with Claude's
    extraction, when it found a real (non-null) value. company_description
    is left as None (and thus omitted in the email) unless Claude found an
    actual company-description section - never fabricated."""
    if result.get("location"):
        job["location"] = result["location"]
    if result.get("company_name"):
        job["company_name"] = result["company_name"]
    if result.get("company_description"):
        job["company_description"] = result["company_description"]


def get_telegram_message_marker(message, track):
    """Cheap, per-message pre-check key - NOT the dedup key used to decide
    whether a job gets sent (see canonical_job_id for that). Lets a run
    skip the network fetch for a literal Telegram message it has already
    processed before, which matters more now that the lookback window is
    widened dynamically (see run_state.py) and so can deliberately overlap
    with the previous run's window."""
    return f"{message.id}:{track['id']}"


def print_scored_jobs(track_name, scored_jobs):
    print(f"\n=== {track_name} ({len(scored_jobs)} jobs scored) ===")
    if not scored_jobs:
        print("  No jobs found.")
        return

    for score, reason, job in scored_jobs:
        print(f"\n[{score}/10] {job['title']}")
        print(f"  Company: {job['company_name']}  |  Location: {job['location']}")
        print(f"  Reason: {reason}")
        print(f"  Link: {job['link']}")


def main():
    telegram_api_id = os.environ.get("TELEGRAM_API_ID")
    telegram_api_hash = os.environ.get("TELEGRAM_API_HASH")
    telegram_session_string = os.environ.get("TELEGRAM_SESSION_STRING")
    if not all([telegram_api_id, telegram_api_hash, telegram_session_string]):
        sys.exit(
            "ERROR: TELEGRAM_API_ID, TELEGRAM_API_HASH, and "
            "TELEGRAM_SESSION_STRING environment variables must all be set."
        )

    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    if not anthropic_key:
        sys.exit("ERROR: ANTHROPIC_API_KEY environment variable is not set.")

    gmail_address = os.environ.get("GMAIL_ADDRESS")
    gmail_app_password = os.environ.get("GMAIL_APP_PASSWORD")
    email_to = os.environ.get("EMAIL_TO")
    if not all([gmail_address, gmail_app_password, email_to]):
        sys.exit(
            "ERROR: GMAIL_ADDRESS, GMAIL_APP_PASSWORD, and EMAIL_TO "
            "environment variables must all be set."
        )

    config = load_config()
    group = config["telegram"]["group"]
    configured_hours_lookback = config["telegram"]["hours_lookback"]
    min_score = config["scoring"]["min_score_to_include"]

    client_ai = anthropic.Anthropic()

    seen_jobs_path = REPO_ROOT / config["storage"]["seen_jobs_file"]
    seen = prune_old_entries(load_seen(seen_jobs_path))
    today = date.today().isoformat()

    last_run_path = REPO_ROOT / config["storage"]["last_run_file"]
    last_run_at = load_last_run_at(last_run_path)
    run_started_at = datetime.now(timezone.utc)
    hours_lookback = compute_effective_lookback_hours(configured_hours_lookback, last_run_at, now=run_started_at)
    print(
        f"Telegram lookback: {hours_lookback:.1f}h "
        f"(configured default {configured_hours_lookback}h, last run at {last_run_at.isoformat() if last_run_at else 'never recorded'})"
    )

    with TelegramClient(StringSession(telegram_session_string), int(telegram_api_id), telegram_api_hash) as client:
        messages = fetch_recent_messages(client, group, hours_lookback)

    matched_pairs = filter_messages(messages, config)
    print(f"Telegram: {len(messages)} message(s) fetched, {len(matched_pairs)} matched (message, track) pair(s)")

    resumes = {track["id"]: load_resume(track["resume_file"]) for track in config["tracks"]}
    scored_by_track_id = {track["id"]: [] for track in config["tracks"]}

    # Gather new (not-yet-seen) candidates from both sources into one list
    # before scoring, so they feed the same scoring loop and end up in one
    # combined digest rather than two separate emails. `seen` is only
    # mutated here for messages/jobs already fully resolved in a PRIOR run
    # (safe - there's no loss risk, their fate is already settled); a
    # genuinely new candidate's marker/job_id is tracked separately and
    # only merged into `seen` after the email actually sends (see below) -
    # marking something "seen" before it's been emailed is exactly what
    # silently lost real jobs on 2026-12-30, when the run crashed mid-scoring
    # after already marking that run's earlier successes as seen.
    candidates = []  # (job_id, job, track, telegram_marker_or_None)

    for message, track in matched_pairs:
        marker = get_telegram_message_marker(message, track)
        if marker in seen:
            continue  # this literal message was already resolved before - skip, no fetch needed

        description, url = get_job_description(message.text)
        job = build_job_dict(message, description, url, group)
        job_id = canonical_job_id(job["link"], track["id"])

        if job_id in seen:
            # Already fully resolved via some source in a past run - safe
            # to finalize this message's marker now too, so it's skipped
            # outright (no fetch) if an overlapping future window hits it
            # again.
            seen[marker] = today
            continue

        candidates.append((job_id, job, track, marker))

    greenhouse_matches = fetch_greenhouse_jobs(config, seen=seen)
    print(f"Greenhouse: {len(greenhouse_matches)} new matched job(s)")
    candidates.extend((job_id, job, track, None) for job_id, job, track in greenhouse_matches)

    comeet_matches = fetch_comeet_jobs(config, seen=seen)
    print(f"Comeet: {len(comeet_matches)} new matched job(s)")
    candidates.extend((job_id, job, track, None) for job_id, job, track in comeet_matches)

    # The canonical job_id is now shared across all three sources (see
    # canonical_job_id), so the SAME real posting found two different ways
    # within this single run (e.g. a Telegram-shared link to a job the
    # native Comeet fetch also finds) would otherwise both still be
    # "not yet in `seen`" at this point - each source only checks against
    # the seen dict loaded from disk at the start of the run, not against
    # each other's in-flight candidates - and get scored/sent twice in the
    # same digest. Dedup the combined list before scoring, keeping the
    # first occurrence. (A dropped duplicate's Telegram marker, if any, is
    # deliberately left unmarked here - if the surviving occurrence fails
    # to score below, retrying via this message next run is the safe
    # fallback rather than losing the job entirely.)
    seen_this_run = set()
    deduped_candidates = []
    for job_id, job, track, marker in candidates:
        if job_id in seen_this_run:
            continue
        seen_this_run.add(job_id)
        deduped_candidates.append((job_id, job, track, marker))
    candidates = deduped_candidates

    print(f"{len(candidates)} total new job(s) to score")

    # job_ids (and their Telegram marker, if any) that scored successfully -
    # merged into `seen` only after the email send succeeds below.
    newly_resolved_job_ids = []
    newly_resolved_markers = []
    scoring_failures = 0

    for job_id, job, track, marker in candidates:
        try:
            result = score_job(job, resumes[track["id"]], client_ai)
        except (ScoringTruncatedError, anthropic.APIError, KeyError, ValueError) as exc:
            # One bad job must not take down the whole run - log it, leave
            # it out of `seen` entirely (neither job_id nor marker), and
            # move on; it's naturally retried next run since nothing here
            # marks it as handled.
            scoring_failures += 1
            print(f"  SKIPPED (scoring failed): {job['title']!r} ({job['link']}) - {type(exc).__name__}: {exc}")
            continue

        apply_extracted_fields(job, result)
        scored_by_track_id[track["id"]].append((result["score"], result["reason"], job))
        newly_resolved_job_ids.append(job_id)
        if marker:
            newly_resolved_markers.append(marker)

    if candidates and scoring_failures == len(candidates):
        sys.exit(
            f"ERROR: all {len(candidates)} candidate job(s) failed to score - "
            "aborting without sending a digest or marking anything as seen "
            "(likely a systemic issue, e.g. the Claude API being unavailable)."
        )

    track_results = []
    for track in config["tracks"]:
        scored_jobs = scored_by_track_id[track["id"]]
        scored_jobs.sort(key=lambda entry: entry[0], reverse=True)
        print_scored_jobs(track["name"], scored_jobs)
        track_results.append((track["name"], scored_jobs))

    html_body, included_count = build_email_html(track_results, min_score)
    subject = f"{config['email']['subject_prefix']} - {today}"
    send_email(subject, html_body, gmail_address, gmail_app_password, email_to)
    print(f"\nEmail sent to {email_to}: {included_count} job(s) scoring {min_score}+.")

    # Only now - once the email has actually been sent - mark this run's
    # successfully-scored jobs (and their Telegram markers) as seen. A
    # crash anywhere above leaves them unmarked, so they're naturally
    # retried next run instead of being silently lost.
    for job_id in newly_resolved_job_ids:
        seen[job_id] = today
    for marker in newly_resolved_markers:
        seen[marker] = today
    save_seen(seen_jobs_path, seen)

    # Only recorded once the whole run has succeeded - if anything above
    # raises, the marker stays at the last known-good run, so next time's
    # effective lookback widens to cover all the way back to it rather
    # than silently losing today's gap.
    save_last_run_at(last_run_path, run_started_at)


if __name__ == "__main__":
    main()
