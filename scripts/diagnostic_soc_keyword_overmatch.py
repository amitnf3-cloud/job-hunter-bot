#!/usr/bin/env python3
"""One-off diagnostic: the SOC Analyst track matched nearly every Wiz
posting on Greenhouse (Brand Designer, Renewal Manager, Office Coordinator,
etc.) in a live run. Confirm which soc_analyst keyword is matching across
unrelated postings - almost certainly a generic phrase present in Wiz's
repeated "About Wiz" company boilerplate rather than a real SOC/security
analyst role."""

import sys

import yaml

from fetch_greenhouse_jobs import fetch_company_jobs, extract_visible_text, MAX_DESCRIPTION_LENGTH

CONFIG_PATH = "config/config.yaml"


def main():
    config = yaml.safe_load(open(CONFIG_PATH, encoding="utf-8"))
    soc_track = next(t for t in config["tracks"] if t["id"] == "soc_analyst")
    keywords = [k.lower() for k in soc_track["keywords"]]

    jobs = fetch_company_jobs("wizinc")
    print(f"Fetched {len(jobs)} Wiz jobs")

    hit_counts = {k: 0 for k in keywords}
    sample_shown = set()
    for job in jobs:
        title = job.get("title", "")
        raw_content = job.get("content", "")
        description = extract_visible_text(raw_content)[:MAX_DESCRIPTION_LENGTH] if raw_content else title
        text = f"{title} {description}".lower()
        for kw in keywords:
            if kw in text:
                hit_counts[kw] += 1
                if kw not in sample_shown and kw not in title.lower():
                    sample_shown.add(kw)
                    idx = text.find(kw)
                    print(f"\nKeyword {kw!r} matched title={title!r} (not in title itself)")
                    print(f"  context: ...{text[max(0, idx-80):idx+120]}...")

    print("\n=== Match counts across all Wiz jobs ===")
    for kw, count in sorted(hit_counts.items(), key=lambda x: -x[1]):
        if count:
            print(f"{kw!r}: {count}/{len(jobs)} jobs")


if __name__ == "__main__":
    sys.exit(main())
