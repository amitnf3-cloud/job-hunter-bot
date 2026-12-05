#!/usr/bin/env python3
"""One-off diagnostic: the SOC Analyst track matched nearly every Wiz
posting on Greenhouse (Brand Designer, Renewal Manager, Office Coordinator,
etc.) in a live run - root cause was the standalone "threat intelligence"
keyword matching Wiz's repeated "About Wiz" company boilerplate. Checks
every Greenhouse company (not just Wiz) against the CURRENT soc_analyst
keyword list, to confirm the fix actually fixes it and no other keyword is
similarly over-broad."""

import sys

import yaml

from fetch_greenhouse_jobs import COMPANIES, fetch_company_jobs, extract_visible_text, MAX_DESCRIPTION_LENGTH

CONFIG_PATH = "config/config.yaml"


def main():
    config = yaml.safe_load(open(CONFIG_PATH, encoding="utf-8"))
    soc_track = next(t for t in config["tracks"] if t["id"] == "soc_analyst")
    keywords = [k.lower() for k in soc_track["keywords"]]

    for company_name, token in COMPANIES:
        jobs = fetch_company_jobs(token)
        print(f"\n--- {company_name} ({token}): {len(jobs)} jobs ---")

        hit_counts = {k: 0 for k in keywords}
        shown = set()
        for job in jobs:
            title = job.get("title", "")
            raw_content = job.get("content", "")
            description = extract_visible_text(raw_content)[:MAX_DESCRIPTION_LENGTH] if raw_content else title
            text = f"{title} {description}".lower()
            for kw in keywords:
                if kw in text:
                    hit_counts[kw] += 1
                    if kw not in shown and kw not in title.lower():
                        shown.add(kw)
                        idx = text.find(kw)
                        print(f"  {kw!r} matched title={title!r} (not in title) - context: ...{text[max(0, idx-60):idx+100]}...")

        for kw, count in sorted(hit_counts.items(), key=lambda x: -x[1]):
            if count:
                print(f"  {kw!r}: {count}/{len(jobs)} jobs")


if __name__ == "__main__":
    sys.exit(main())
