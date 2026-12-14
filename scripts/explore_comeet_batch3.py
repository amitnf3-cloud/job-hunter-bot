#!/usr/bin/env python3
"""One-off exploration - NOT part of the production pipeline.

Final verification step for FINAL and RISE (see
explore_comeet_embed_urls.py, which found their real Comeet
references): FINAL's company uid (C0.009) is visible in its own job
URLs, so fetch the reconstructed comeet.com/jobs/final/C0.009 page to
extract the token via COMPANY_DATA; RISE's token+uid were given
directly in a COMEET.init(...) call already, so just confirm them
against the real positions API.

Safe to delete once confirmed and added to fetch_comeet_jobs.py.
"""

import json
import re

import requests

USER_AGENT = "Mozilla/5.0 (compatible; JobHunterBot/1.0)"
REQUEST_TIMEOUT_SECONDS = 15

COMPANY_DATA_RE = re.compile(r"COMPANY_DATA\s*=\s*(\{.*?\});", re.DOTALL)


def try_positions_api(uid, token):
    url = f"https://www.comeet.co/careers-api/2.0/company/{uid}/positions"
    try:
        response = requests.get(url, params={"token": token}, timeout=REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
    except requests.RequestException as e:
        return None, str(e)
    return response, None


def report_positions(response):
    print(f"  Positions API -> HTTP {response.status_code}")
    if response.status_code == 200:
        try:
            data = response.json()
            positions = data if isinstance(data, list) else data.get("positions", data)
            count = len(positions) if isinstance(positions, list) else "unknown shape"
            print(f"  Position count: {count}")
        except (ValueError, AttributeError) as e:
            print(f"  Could not parse response: {e}")
    else:
        print(f"  Response snippet: {response.text[:300]}")


def main():
    print("=== FINAL (reconstructing comeet.com/jobs/final/C0.009) ===")
    url = "https://www.comeet.com/jobs/final/C0.009"
    try:
        response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"  FAILED to fetch page: {e}")
    else:
        match = COMPANY_DATA_RE.search(response.text)
        if not match:
            print(f"  COMPANY_DATA not found (page length={len(response.text)})")
        else:
            company_data = json.loads(match.group(1))
            token = company_data.get("token")
            uid = company_data.get("company_uid") or "C0.009"
            print(f"  Extracted token={token!r}  uid={uid!r}")
            if token:
                resp, err = try_positions_api(uid, token)
                if err:
                    print(f"  Positions API request FAILED: {err}")
                else:
                    report_positions(resp)

    print("\n=== RISE (confirmed uid=A9.000 token from COMEET.init) ===")
    resp, err = try_positions_api("A9.000", "9A043609A039C02680268030204D00134039C0")
    if err:
        print(f"  Positions API request FAILED: {err}")
    else:
        report_positions(resp)


if __name__ == "__main__":
    main()
