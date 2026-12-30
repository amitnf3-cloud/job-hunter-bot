#!/usr/bin/env python3
"""One-off diagnostic - NOT part of the production pipeline.

Shows how many CURRENT live postings (across every Greenhouse and Comeet
company already wired in) each newly-added soc_analyst keyword matches,
and which companies/titles those are - so the additions can be sanity
checked against real data before going live (same reasoning as the
"threat intelligence" overmatch bug: a keyword that matches everything is
as useless as one that matches nothing). No secrets needed - both APIs
are public/unauthenticated.

Safe to delete once the new keywords are confirmed reasonable.
"""

import sys

import yaml

from fetch_greenhouse_jobs import COMPANIES as GREENHOUSE_COMPANIES, fetch_company_jobs
from fetch_comeet_jobs import COMPANIES as COMEET_COMPANIES, fetch_company_positions
from fetch_job_description import extract_visible_text
from fetch_job_description import MAX_DESCRIPTION_LENGTH

CONFIG_PATH = "config/config.yaml"

# The keywords added in this change (see config.yaml's soc_analyst track) -
# listed explicitly here rather than diffed automatically, so this stays
# correct even if config.yaml changes again later.
NEW_KEYWORDS = [
    "threat detection engineer",
    "detection engineer",
    "detection engineering",
    "threat hunter",
    "threat hunting analyst",
    "grc analyst",
    "grc specialist",
    "cyber risk analyst",
    "security risk analyst",
    "information security risk",
    "אנליסט סיכוני סייבר",
    "אנליסט grc",
    "מהנדס זיהוי איומים",
    "צייד איומים",
]


def gather_greenhouse_texts():
    texts = []  # (company, title, text_for_matching)
    for company_name, token in GREENHOUSE_COMPANIES:
        for job in fetch_company_jobs(token):
            title = job.get("title", "")
            raw_content = job.get("content", "")
            description = extract_visible_text(raw_content)[:MAX_DESCRIPTION_LENGTH] if raw_content else title
            texts.append((company_name, title, f"{title} {description}"))
    return texts


def gather_comeet_texts():
    texts = []  # (company, title, text_for_matching) - title+department only,
    # matching the exact text matching_tracks() is run against in
    # fetch_comeet_jobs.py (no full description, by design - see that
    # module's docstring).
    for company_name, uid, token in COMEET_COMPANIES:
        for position in fetch_company_positions(uid, token):
            title = position.get("name", "")
            department = position.get("department", "")
            texts.append((company_name, title, f"{title} {department}"))
    return texts


def main():
    config = yaml.safe_load(open(CONFIG_PATH, encoding="utf-8"))
    soc_keywords = next(t for t in config["tracks"] if t["id"] == "soc_analyst")["keywords"]
    missing = [k for k in NEW_KEYWORDS if k not in soc_keywords]
    if missing:
        print(f"WARNING: these NEW_KEYWORDS are not in config.yaml's soc_analyst track: {missing}")

    print("Fetching live Greenhouse postings...")
    greenhouse_texts = gather_greenhouse_texts()
    print(f"  {len(greenhouse_texts)} Greenhouse jobs fetched")

    print("Fetching live Comeet postings...")
    comeet_texts = gather_comeet_texts()
    print(f"  {len(comeet_texts)} Comeet jobs fetched")

    all_texts = greenhouse_texts + comeet_texts

    print(f"\n=== Match counts per new keyword, across {len(all_texts)} live postings ===")
    for keyword in NEW_KEYWORDS:
        kw_lower = keyword.lower()
        matches = [(company, title) for company, title, text in all_texts if kw_lower in text.lower()]
        print(f"\n{keyword!r}: {len(matches)} match(es)")
        for company, title in matches[:10]:
            print(f"    - {company}: {title}")
        if len(matches) > 10:
            print(f"    ... and {len(matches) - 10} more")


if __name__ == "__main__":
    sys.exit(main())
