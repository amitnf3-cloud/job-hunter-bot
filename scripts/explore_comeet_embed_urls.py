#!/usr/bin/env python3
"""One-off exploration - NOT part of the production pipeline.

FINAL and RISE were flagged by the company-list triage as containing a
"comeet.co"/"comeet.com" substring somewhere in their raw HTML, but a
direct fetch of their own page found no COMPANY_DATA variable - so the
Comeet reference is probably an iframe/script src pointing to the real
comeet.com-hosted page, not an inline embed. Finds every comeet.co(m)
URL referenced in their HTML (iframe src, script src, link href, etc.)
so the real careers-page URL can be fetched directly next.

Safe to delete once the real Comeet URL for each is confirmed.
"""

import re

import requests

USER_AGENT = "Mozilla/5.0 (compatible; JobHunterBot/1.0)"
REQUEST_TIMEOUT_SECONDS = 15

CANDIDATES = [
    ("FINAL", "https://www.final.co.il/career/"),
    ("RISE", "https://site.risecodes.com/careers-rise"),
]

COMEET_URL_RE = re.compile(r'https?://[a-z0-9.\-]*comeet\.co[a-z]*[^\s"\'<>)]*', re.IGNORECASE)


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
        matches = sorted(set(COMEET_URL_RE.findall(html)))
        print(f"  Found {len(matches)} distinct comeet URL(s):")
        for m in matches[:15]:
            print(f"    {m}")

        if not matches:
            # Broader net: just find raw occurrences of "comeet" with context.
            lowered = html.lower()
            idx = lowered.find("comeet")
            count = 0
            while idx != -1 and count < 5:
                print(f"    context @ {idx}: ...{html[max(0, idx-100):idx+150]}...")
                idx = lowered.find("comeet", idx + 1)
                count += 1


if __name__ == "__main__":
    main()
