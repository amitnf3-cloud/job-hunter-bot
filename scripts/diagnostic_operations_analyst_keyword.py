#!/usr/bin/env python3
"""One-off diagnostic - NOT part of the production pipeline.

Checks the new "operations analyst" project_manager keyword against every
CURRENT live Greenhouse/Comeet posting: how many it matches, which ones,
and specifically whether any of them also mention "security operations
analyst" (soc_analyst's own keyword) - which the new exclude_keywords
entry should keep out of the project_manager track. No secrets needed.

Safe to delete once the addition is confirmed reasonable.
"""

import sys

import yaml

from fetch_greenhouse_jobs import COMPANIES as GREENHOUSE_COMPANIES, fetch_company_jobs
from fetch_comeet_jobs import COMPANIES as COMEET_COMPANIES, fetch_company_positions
from fetch_job_description import extract_visible_text, MAX_DESCRIPTION_LENGTH
from filter_messages import matching_tracks

CONFIG_PATH = "config/config.yaml"


def gather_greenhouse_texts():
    texts = []
    for company_name, token in GREENHOUSE_COMPANIES:
        for job in fetch_company_jobs(token):
            title = job.get("title", "")
            raw_content = job.get("content", "")
            description = extract_visible_text(raw_content)[:MAX_DESCRIPTION_LENGTH] if raw_content else title
            texts.append((company_name, title, f"{title} {description}"))
    return texts


def gather_comeet_texts():
    texts = []
    for company_name, uid, token in COMEET_COMPANIES:
        for position in fetch_company_positions(uid, token):
            title = position.get("name", "")
            department = position.get("department", "")
            texts.append((company_name, title, f"{title} {department}"))
    return texts


def main():
    config = yaml.safe_load(open(CONFIG_PATH, encoding="utf-8"))
    tracks = config["tracks"]

    print("Fetching live Greenhouse postings...")
    greenhouse_texts = gather_greenhouse_texts()
    print(f"  {len(greenhouse_texts)} Greenhouse jobs fetched")

    print("Fetching live Comeet postings...")
    comeet_texts = gather_comeet_texts()
    print(f"  {len(comeet_texts)} Comeet jobs fetched")

    all_texts = greenhouse_texts + comeet_texts

    kw = "operations analyst"
    print(f"\n=== Postings whose text contains {kw!r} ===")
    for company, title, text in all_texts:
        if kw in text.lower():
            matched_tracks = [t["id"] for t in matching_tracks(text, tracks)]
            flag = " <-- contains 'security operations analyst'" if "security operations analyst" in text.lower() else ""
            print(f"  - {company}: {title!r} -> matched tracks: {matched_tracks}{flag}")

    print("\n=== Sanity check: any posting matching project_manager that also mentions 'security operations analyst'? ===")
    leaks = [
        (company, title)
        for company, title, text in all_texts
        if "security operations analyst" in text.lower() and "project_manager" in [t["id"] for t in matching_tracks(text, tracks)]
    ]
    print(f"  {len(leaks)} leak(s) found" + (": " + str(leaks) if leaks else " - exclude_keywords working correctly"))


if __name__ == "__main__":
    sys.exit(main())
