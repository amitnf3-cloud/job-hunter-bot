#!/usr/bin/env python3
"""One-off exploration - NOT part of the production pipeline.

Follow-up to explore_comeet.py, for 4 new candidates surfaced by the
company-list platform triage (diagnostic_company_list_triage.py):
Paragon and a second Abra board (abra_rnd) are direct comeet.com URLs;
FINAL and RISE are the companies' OWN domains that embed a Comeet widget
(COMPANY_DATA was found in their raw HTML even though the URL never
changes to comeet.com) - so for those two, fetch their own URL directly
rather than reconstructing a comeet.com/jobs/{slug}/{uid} URL.

Safe to delete once these uid/token pairs are confirmed and added to
fetch_comeet_jobs.py.
"""

import json
import re

import requests

USER_AGENT = "Mozilla/5.0 (compatible; JobHunterBot/1.0)"
REQUEST_TIMEOUT_SECONDS = 10

# (display name, URL to fetch directly - either a comeet.com page or the
# company's own domain that embeds COMPANY_DATA)
CANDIDATES = [
    ("Paragon", "https://www.comeet.com/jobs/paragon/76.006"),
    ("Abra R&D", "https://www.comeet.com/jobs/abra_rnd/15.007"),
    ("FINAL", "https://www.final.co.il/career/"),
    ("RISE", "https://site.risecodes.com/careers-rise"),
]

COMPANY_DATA_RE = re.compile(r"COMPANY_DATA\s*=\s*(\{.*?\});", re.DOTALL)


def fetch_page(url):
    try:
        response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
    except requests.RequestException as e:
        return None, str(e)
    return response.text, None


def extract_company_data(html):
    match = COMPANY_DATA_RE.search(html)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def try_positions_api(uid, token):
    url = f"https://www.comeet.co/careers-api/2.0/company/{uid}/positions"
    try:
        response = requests.get(url, params={"token": token}, timeout=REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
    except requests.RequestException as e:
        return None, str(e)
    return response, None


def main():
    for name, url in CANDIDATES:
        print(f"\n=== {name} ({url}) ===")
        html, err = fetch_page(url)
        if err:
            print(f"  FAILED to fetch page: {err}")
            continue

        company_data = extract_company_data(html)
        if not company_data:
            print(f"  COMPANY_DATA not found in HTML (page length={len(html)})")
            idx = html.find("COMPANY_DATA")
            if idx != -1:
                print(f"  Context: ...{html[max(0, idx-50):idx+300]}...")
            continue

        print(f"  COMPANY_DATA keys: {list(company_data.keys())}")
        token = company_data.get("token") or company_data.get("company_token") or company_data.get("Token")
        uid = company_data.get("uid") or company_data.get("company_uid")
        print(f"  Extracted token={token!r}  uid={uid!r}")

        if not token or not uid:
            print("  Missing token or uid - dumping full object for inspection:")
            print(f"  {json.dumps(company_data)[:1000]}")
            continue

        response, err = try_positions_api(uid, token)
        if err:
            print(f"  Positions API request FAILED: {err}")
            continue
        print(f"  Positions API -> HTTP {response.status_code}")
        if response.status_code == 200:
            try:
                data = response.json()
                positions = data if isinstance(data, list) else data.get("positions", data)
                count = len(positions) if isinstance(positions, list) else "unknown shape"
                print(f"  Position count: {count}")
                if isinstance(positions, list) and positions:
                    print(f"  Sample position: {json.dumps(positions[0])[:400]}")
            except (ValueError, AttributeError) as e:
                print(f"  Could not parse response as JSON: {e}")
                print(f"  Raw response snippet: {response.text[:300]}")
        else:
            print(f"  Response snippet: {response.text[:300]}")


if __name__ == "__main__":
    main()
