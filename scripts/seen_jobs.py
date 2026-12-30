#!/usr/bin/env python3
"""Track which jobs have already been found, so the same job is never
included twice. Jobs are keyed by a stable ID mapped to the date they were
first seen. Entries older than MAX_AGE_DAYS are dropped so the file
doesn't grow forever.
"""

import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

MAX_AGE_DAYS = 60


def load_seen(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def save_seen(path: Path, seen: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(seen, f, indent=2, sort_keys=True)
        f.write("\n")


def prune_old_entries(seen: dict, max_age_days: int = MAX_AGE_DAYS) -> dict:
    cutoff = date.today() - timedelta(days=max_age_days)
    return {
        job_id: seen_date
        for job_id, seen_date in seen.items()
        if date.fromisoformat(seen_date) >= cutoff
    }


def canonicalize_link(link: str) -> str:
    """Normalize a job URL for cross-source dedup: the same real posting
    can be reached two ways - a Telegram message sharing a link to a
    company's Comeet/Greenhouse page (with utm_* tracking params tacked
    on), and that same source's own native listing (no tracking params) -
    which previously produced two different dedup keys and let the same
    job get sent twice. Strips only utm_* query params (not the whole
    query string, in case a platform's real job identity ever depends on
    a non-utm param), drops any fragment, and lowercases the host so
    differently-cased hosts still match."""
    parsed = urlparse(link)
    kept_params = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    normalized = parsed._replace(netloc=parsed.netloc.lower(), query=urlencode(kept_params), fragment="")
    return urlunparse(normalized)


def canonical_job_id(link: str, track_id: str) -> str:
    """Shared dedup key for every source (Telegram, Greenhouse, Comeet),
    based on the job's real-world link rather than a source-specific
    message/position id - so the same job found two different ways is
    recognized as the same job. Existing seen_jobs.json entries keyed the
    old, source-specific way are simply left alone (unused going forward,
    pruned by prune_old_entries() like any other entry) rather than
    migrated - loading/saving a dict of arbitrary string keys doesn't
    care which scheme produced them."""
    return f"link:{canonicalize_link(link)}:{track_id}"
