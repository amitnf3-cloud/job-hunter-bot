#!/usr/bin/env python3
"""Local, offline tests for the three fixes in this change set - no
secrets, no network, pure logic:

1. seen_jobs.canonical_job_id() - cross-source dedup key based on the
   job's link with utm_* params stripped.
2. run_state.compute_effective_lookback_hours() - the dynamic Telegram
   lookback window.

Run directly: python scripts/test_dedup_and_lookback.py
Exits non-zero and prints the failing assertion if anything is wrong.
"""

import sys
from datetime import datetime, timedelta, timezone

from seen_jobs import canonicalize_link, canonical_job_id
from run_state import compute_effective_lookback_hours, MAX_LOOKBACK_HOURS


def test_canonicalize_link_strips_utm_only():
    with_utm = "https://www.comeet.com/jobs/mprest/38.005/junior-project-manager/16.07F?utm_source=telegram&utm_medium=HiTech_Jobs_In_Israel&utm_campaign=job-updates"
    without_utm = "https://www.comeet.com/jobs/mprest/38.005/junior-project-manager/16.07F"
    assert canonicalize_link(with_utm) == canonicalize_link(without_utm), (
        f"utm-stripped forms should match:\n  {canonicalize_link(with_utm)}\n  {canonicalize_link(without_utm)}"
    )

    # A non-utm query param must NOT be silently dropped - only utm_* is.
    with_real_param = "https://example.com/job?id=123&utm_source=telegram"
    assert canonicalize_link(with_real_param) == "https://example.com/job?id=123", canonicalize_link(with_real_param)


def test_canonicalize_link_is_host_case_insensitive_and_drops_fragment():
    a = "https://WWW.Example.com/jobs/view/4500891155/#apply"
    b = "https://www.example.com/jobs/view/4500891155/"
    assert canonicalize_link(a) == canonicalize_link(b), (canonicalize_link(a), canonicalize_link(b))


def test_canonical_job_id_cross_source_collision():
    """The actual bug this fixes: the same real posting reached via a
    Telegram-shared link (with utm params) and via the native Comeet
    source (no utm params) must land on the SAME key, so the second
    source's fetch recognizes it as already-seen."""
    telegram_link = "https://www.comeet.com/jobs/codevalue/81.009/pmo/F8.674?utm_source=telegram&utm_medium=HiTech_Jobs_In_Israel"
    comeet_native_link = "https://www.comeet.com/jobs/codevalue/81.009/pmo/F8.674"
    telegram_job_id = canonical_job_id(telegram_link, "project_manager")
    comeet_job_id = canonical_job_id(comeet_native_link, "project_manager")
    assert telegram_job_id == comeet_job_id, (telegram_job_id, comeet_job_id)

    # Different tracks for the same link must still be distinct entries -
    # a job can legitimately match more than one track.
    other_track_job_id = canonical_job_id(comeet_native_link, "soc_analyst")
    assert other_track_job_id != comeet_job_id


def test_compute_effective_lookback_no_last_run_uses_default():
    now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
    result = compute_effective_lookback_hours(24, None, now=now)
    assert result == 24, result


def test_compute_effective_lookback_widens_for_a_late_run():
    """Reproduces the observed real gap: Dec 27 run finished 16:02 UTC,
    Dec 28 run started 19:57 UTC - a ~27h55m gap, which a fixed 24h window
    would have silently missed messages during."""
    last_run_at = datetime(2026, 12, 27, 16, 2, 9, tzinfo=timezone.utc)
    now = datetime(2026, 12, 28, 19, 57, 34, tzinfo=timezone.utc)
    result = compute_effective_lookback_hours(24, last_run_at, now=now)
    expected_gap_hours = (now - last_run_at).total_seconds() / 3600
    assert result > 24, f"expected widened window, got {result}"
    assert abs(result - (expected_gap_hours + 0.5)) < 0.01, (result, expected_gap_hours)


def test_compute_effective_lookback_never_below_default():
    """A short gap (e.g. a manual re-trigger minutes after a success)
    must not narrow the window below the configured floor."""
    last_run_at = datetime(2026, 12, 28, 19, 0, tzinfo=timezone.utc)
    now = datetime(2026, 12, 28, 19, 10, tzinfo=timezone.utc)
    result = compute_effective_lookback_hours(24, last_run_at, now=now)
    assert result == 24, result


def test_compute_effective_lookback_capped_for_a_very_stale_marker():
    last_run_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    now = datetime(2026, 12, 28, tzinfo=timezone.utc)
    result = compute_effective_lookback_hours(24, last_run_at, now=now)
    assert result == MAX_LOOKBACK_HOURS, result


def main():
    tests = [
        test_canonicalize_link_strips_utm_only,
        test_canonicalize_link_is_host_case_insensitive_and_drops_fragment,
        test_canonical_job_id_cross_source_collision,
        test_compute_effective_lookback_no_last_run_uses_default,
        test_compute_effective_lookback_widens_for_a_late_run,
        test_compute_effective_lookback_never_below_default,
        test_compute_effective_lookback_capped_for_a_very_stale_marker,
    ]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"PASS: {test.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL: {test.__name__}: {e}")

    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
