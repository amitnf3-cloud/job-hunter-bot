#!/usr/bin/env python3
"""One-off exploration - NOT part of the production pipeline.

Intel and CrowdStrike were flagged as "Workday" by the company-list
triage (diagnostic_company_list_triage.py) because their OWN career
pages' raw HTML contains a "myworkdayjobs.com"/"wday/cxs" reference
somewhere (their visible URL itself didn't change) - most likely a link
to their real Workday-hosted application portal. Finds and prints that
real Workday URL, then checks whether Workday's search/listing endpoint
(not just the single-job CXS endpoint fetch_job_description.py already
uses) is reachable without auth, to see if a Greenhouse-style
company-wide job-listing fetcher is feasible for these.

Safe to delete once the Workday listing approach is confirmed or ruled
out.
"""

import json
import re

import requests

USER_AGENT = "Mozilla/5.0 (compatible; JobHunterBot/1.0)"
REQUEST_TIMEOUT_SECONDS = 15

CANDIDATES = [
    ("Intel", "https://www.intel.com/content/www/us/en/jobs/life-at-intel.html"),
    ("CrowdStrike", "https://www.crowdstrike.com/en-us/careers/"),
]

WORKDAY_URL_RE = re.compile(r'https?://[a-z0-9.\-]+\.myworkdayjobs\.com[^\s"\'<>]*', re.IGNORECASE)
WORKDAY_HOST_RE = re.compile(r'([a-z0-9\-]+)\.(wd\d+)\.myworkdayjobs\.com', re.IGNORECASE)


def main():
    for name, url in CANDIDATES:
        print(f"\n=== {name} ({url}) ===")
        try:
            response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
            response.raise_for_status()
        except requests.RequestException as e:
            print(f"  FAILED to fetch page: {e}")
            continue

        html = response.text
        matches = sorted(set(WORKDAY_URL_RE.findall(html)))
        print(f"  Found {len(matches)} distinct myworkdayjobs.com URL(s) in the page:")
        for m in matches[:10]:
            print(f"    {m}")

        if not matches:
            print("  No embedded Workday URL found - skipping API probe.")
            continue

        sample_url = matches[0]
        host_match = WORKDAY_HOST_RE.search(sample_url)
        if not host_match:
            print(f"  Could not parse tenant/wdN out of: {sample_url}")
            continue
        tenant, wdn = host_match.groups()

        # Workday career sites have a "site" segment in the path, e.g.
        # https://tenant.wd1.myworkdayjobs.com/en-US/SiteName/job/...
        path_parts = [p for p in sample_url.split("/") if p]
        print(f"  Parsed tenant={tenant!r}  wdN={wdn!r}  path_parts={path_parts}")

        # Try the most likely public listing/search endpoint shape.
        for site_guess in path_parts:
            listing_url = f"https://{tenant}.{wdn}.myworkdayjobs.com/wday/cxs/{tenant}/{site_guess}/jobs"
            try:
                resp = requests.post(
                    listing_url,
                    json={"appliedFacets": {}, "limit": 5, "offset": 0, "searchText": ""},
                    timeout=REQUEST_TIMEOUT_SECONDS,
                    headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"},
                )
            except requests.RequestException as e:
                print(f"  POST {listing_url} FAILED: {e}")
                continue
            print(f"  POST {listing_url} -> HTTP {resp.status_code}")
            if resp.status_code == 200:
                try:
                    data = resp.json()
                    print(f"    Keys: {list(data.keys())}")
                    print(f"    Sample: {json.dumps(data)[:500]}")
                except (ValueError, AttributeError):
                    print(f"    Non-JSON response: {resp.text[:200]}")
                break  # found a working site segment, stop guessing


if __name__ == "__main__":
    main()
