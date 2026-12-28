#!/usr/bin/env python3
"""Tracks when the daily pipeline last completed, so the Telegram lookback
window can cover exactly the gap since then instead of a fixed 24h -
GitHub's scheduler runs this workflow hours late and at wildly varying
times from day to day (confirmed live: run start times for one week
ranged from 09:12 UTC's scheduled time to as late as 19:57 UTC, with
gaps between consecutive runs as large as ~28h), so a fixed 24h window
silently misses Telegram messages posted in that gap. Safe to widen,
since Telegram messages are deduped by message ID (seen_jobs.py) -
re-covering a message already seen just costs a cheap lookup, not a
resend.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# However stale the recorded last-run time is, never compute a lookback
# window wider than this - bounded further in practice by
# fetch_telegram_messages.MAX_MESSAGES regardless.
MAX_LOOKBACK_HOURS = 24 * 7

# Added on top of the raw gap since the last run, to absorb the time the
# previous run itself took to execute (the marker is written at the very
# end of a successful run, slightly after the Telegram fetch actually
# happened) and general clock slop.
SAFETY_MARGIN_HOURS = 0.5


def load_last_run_at(path: Path) -> Optional[datetime]:
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return datetime.fromisoformat(data["last_run_at"])
    except (json.JSONDecodeError, KeyError, ValueError):
        return None


def save_last_run_at(path: Path, when: datetime) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"last_run_at": when.isoformat()}, f, indent=2)
        f.write("\n")


def compute_effective_lookback_hours(
    configured_default_hours: float,
    last_run_at: Optional[datetime],
    now: Optional[datetime] = None,
    max_hours: float = MAX_LOOKBACK_HOURS,
    safety_margin_hours: float = SAFETY_MARGIN_HOURS,
) -> float:
    """Widen the lookback window to cover the actual gap since the last
    run, never narrower than the configured default (handles a missing
    last-run marker - first run ever, or one that crashed before ever
    completing - and an unexpectedly short gap, e.g. a manual re-trigger
    minutes after a success) and never wider than max_hours (a sane
    ceiling in case the marker is very stale, e.g. the workflow was
    disabled for a long stretch)."""
    if last_run_at is None:
        return configured_default_hours

    now = now or datetime.now(timezone.utc)
    gap_hours = (now - last_run_at).total_seconds() / 3600
    effective = gap_hours + safety_margin_hours
    effective = max(effective, configured_default_hours)
    effective = min(effective, max_hours)
    return effective
