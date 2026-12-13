#!/usr/bin/env python3
"""One-off diagnostic - NOT part of the production pipeline.

Checks what a plain HTTP GET actually returns for a real LinkedIn job
"View job" link (stripped of tracking params), to find out whether any
real requirements/description text is reachable without logging in, or
whether it's fully gated behind a login wall - before deciding whether a
LinkedIn-email-based source is worth building.
"""

import sys
import time

import requests

from fetch_job_description import extract_visible_text, MIN_DESCRIPTION_LENGTH

USER_AGENT = "Mozilla/5.0 (compatible; JobHunterBot/1.0)"
REQUEST_TIMEOUT_SECONDS = 10
DELAY_BETWEEN_REQUESTS_SECONDS = 8

REQUIREMENT_SIGNAL_WORDS = [
    "qualifications",
    "requirements",
    "responsibilities",
    "years of experience",
    "what you'll do",
    "what you will do",
    "who we are looking for",
]

# Real "View job" links pulled from actual LinkedIn job-alert emails,
# stripped down to the bare /jobs/view/{id}/ path (tracking params removed).
SAMPLE_URLS = [
    "https://www.linkedin.com/jobs/view/4500891155/",  # Data Operations Team Lead, Harmonya
    "https://www.linkedin.com/jobs/view/4498764593/",  # Digital & CRM Business Analyst, Allot
    "https://www.linkedin.com/jobs/view/4495460999/",  # SAP Migration Specialist, Yael Group
]


def main():
    for i, url in enumerate(SAMPLE_URLS):
        if i > 0:
            time.sleep(DELAY_BETWEEN_REQUESTS_SECONDS)

        print("=" * 80)
        print(url)
        print("=" * 80)
        try:
            response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
        except requests.RequestException as exc:
            print(f"-> Request failed: {exc}")
            continue

        print(f"-> HTTP {response.status_code}, {len(response.text)} raw HTML chars")
        text = extract_visible_text(response.text)
        print(f"-> Extracted visible text: {len(text)} chars (min useful length is {MIN_DESCRIPTION_LENGTH})")

        found_signals = [w for w in REQUIREMENT_SIGNAL_WORDS if w in text.lower()]
        print(f"-> Requirement-signal words found: {found_signals or 'NONE'}")
        print(f"-> First 3000 chars: {text[:3000]!r}")
        print()


if __name__ == "__main__":
    sys.exit(main())
