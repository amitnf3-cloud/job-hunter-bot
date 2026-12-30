#!/usr/bin/env python3
"""Fetch job postings from Comeet's public Careers API - a third job
source alongside Telegram and Greenhouse, feeding the same
score_job()/dedup/email pipeline for one combined daily digest. (JobNet
was dropped as a source - see run_daily_pipeline.py.)

Covers the 14 companies confirmed (via manual exploration, see
explore_comeet.py, explore_comeet_batch2.py, and
explore_comeet_batch3.py) to expose a working Comeet Careers API with a
resolvable company uid + token. mend.io and HiBob use a different HTML
template that our COMPANY_DATA extractor couldn't parse - tracked
separately rather than blocking the rest.

Unlike Greenhouse, Comeet's API has no description field anywhere -
confirmed live on both the positions list AND the single-position detail
endpoint, for every company checked. The hosted position page's VISIBLE
text is also useless - confirmed live that it's just Comeet's own site
chrome/error shell, identical across every job, because the real
description is rendered client-side (Angular) from a `POSITION_DATA` JSON
blob embedded inside a <script> tag, which a generic script-stripping
text extractor never sees. The real content lives in that JSON at
custom_fields.details[].value (field name "Description"), confirmed live
in both English (Pentera) and Hebrew (Abra) postings - so it's extracted
directly via regex + json, with the (shorter, SEO-truncated but still
real) `og:description` meta tag as a fallback, and the bare title as the
last resort. Fetched only for track/location matches, not the full
listing, to keep this cheap.
"""

import html as html_module
import json
import re

import requests

from fetch_job_description import extract_visible_text, MAX_DESCRIPTION_LENGTH
from filter_messages import matching_tracks
from seen_jobs import canonical_job_id

API_BASE = "https://www.comeet.co/careers-api/2.0/company"
USER_AGENT = "Mozilla/5.0 (compatible; JobHunterBot/1.0)"
REQUEST_TIMEOUT_SECONDS = 10

DESCRIPTION_FIELD_RE = re.compile(r'"name"\s*:\s*"Description"\s*,\s*"value"\s*:\s*"((?:[^"\\]|\\.)*)"')
OG_DESCRIPTION_RE = re.compile(r'<meta[^>]+property="og:description"[^>]+content="([^"]*)"', re.IGNORECASE)

# (display name, Comeet company uid, Comeet public token) - both are
# deliberately embedded in that company's own public careers page HTML
# (client-side, for Comeet's own embed widget to call), so they're public
# read-only identifiers, not secrets. Confirmed via live exploration
# against the real API (see explore_comeet.py).
COMPANIES = [
    ("Lasso Security", "F9.008", "9F845C81DE813F045C84FC031D845C89F89F8"),
    ("mPrest", "38.005", "835313E290939730106A313E0189F2909"),
    ("Natural Intelligence", "71.001", "1715C47357355C45C4A17CF9CF9735"),
    ("Elementor", "A3.00F", "3AF126BB0D161A3AF161A00B0D126B"),
    ("Landa", "A4.000", "4A017201720250012802060DE0DE002060"),
    ("Skai", "22.00A", "22A8A81150454CFC115022AAD2F26137A"),
    ("BioCatch", "03.00E", "30EF4630E92A1562156292A92A61C92A"),
    ("CodeValue", "81.009", "1896249367AD189DD1C48ABFDD1189"),
    ("Pentera", "C5.00D", "5CD1D013435289B343501D012E682E68289B"),
    ("Abra", "12.003", "21384C109806394262131098213426"),
    # Added from the user's shared 75-company list (see
    # diagnostic_company_list_triage.py / explore_comeet_batch2.py) -
    # confirmed live via the real positions API.
    ("Paragon", "76.006", "67626C46762D3A33B02D3A204E26C4676676"),
    # A second, distinct Abra board (not a duplicate of the "Abra" entry
    # above - different uid/token, confirmed live, 89 open positions vs.
    # the other board's count) - likely their R&D-specific careers page.
    ("Abra R&D", "15.007", "517197323A1A2E1973A2E145CA2E0A2E"),
    # Confirmed live too, found via a different route than COMPANY_DATA -
    # see explore_comeet_embed_urls.py / explore_comeet_batch3.py:
    # FINAL's own domain links to comeet.com/jobs/final/{uid}, and RISE's
    # page runs a COMEET.init({token, company-uid}) call directly.
    ("FINAL", "C0.009", "C9324192025B6483EDC971125B"),
    ("RISE", "A9.000", "9A043609A039C02680268030204D00134039C0"),
]


def fetch_company_positions(uid, token, timeout=REQUEST_TIMEOUT_SECONDS):
    """Return the raw position list for one company's Comeet board, or an
    empty list if the uid/token is wrong, the board is empty, or the
    request fails."""
    url = f"{API_BASE}/{uid}/positions"
    try:
        response = requests.get(url, params={"token": token}, timeout=timeout, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
    except requests.RequestException:
        return []
    data = response.json()
    return data if isinstance(data, list) else data.get("positions", [])


def fetch_position_description(url, timeout=REQUEST_TIMEOUT_SECONDS):
    """Extract the real job description from a Comeet-hosted position
    page. Tries the embedded POSITION_DATA custom field first (full,
    untruncated HTML, confirmed present in both English and Hebrew
    postings); falls back to the og:description meta tag (real but
    SEO-truncated); returns None if neither is present, letting the
    caller fall back to the bare title."""
    try:
        response = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
    except requests.RequestException:
        return None
    page_html = response.text

    match = DESCRIPTION_FIELD_RE.search(page_html)
    if match:
        try:
            raw_html_description = json.loads(f'"{match.group(1)}"')
        except json.JSONDecodeError:
            raw_html_description = None
        if raw_html_description:
            text = extract_visible_text(raw_html_description)
            if text:
                return text[:MAX_DESCRIPTION_LENGTH]

    match = OG_DESCRIPTION_RE.search(page_html)
    if match:
        text = html_module.unescape(match.group(1)).strip()
        if text:
            return text[:MAX_DESCRIPTION_LENGTH]

    return None


def build_job_dict(title, company_name, location, description, link):
    """Shaped identically to the other sources' build_job_dict() output,
    so all sources feed the same score_job() call and email rendering."""
    return {
        "title": title,
        "company_name": company_name,
        "location": location,
        "company_description": None,
        "description": description,
        "link": link,
    }


def get_job_id(link, track):
    """Shared link-based dedup key (seen_jobs.canonical_job_id) - the same
    real posting can also surface via a Telegram-shared link to this exact
    hosted page, so keying by Comeet's own position uid would let it get
    sent twice under two different keys."""
    return canonical_job_id(link, track["id"])


def _location_is_relevant(location):
    """Same lesson learned from Greenhouse: Comeet-hosted boards can be
    global company-wide listings too (confirmed live - Skai's NYC
    posting has country='US'), with a clean structured location field
    per job - so, unlike Telegram/JobNet's Israel-only sources, default
    to EXCLUDE unless the location's country code is explicitly Israel."""
    return (location or {}).get("country") == "IL"


def fetch_comeet_jobs(config, seen=None):
    """Return a list of (job_id, job, track) tuples for Comeet postings
    matching a track's keywords and the Israel-only location filter.
    Postings whose job_id is already in `seen` are skipped before the
    (network-costly) description fetch, not just before scoring."""
    seen = seen or {}
    tracks = config["tracks"]

    matched = []
    for company_name, uid, token in COMPANIES:
        for position in fetch_company_positions(uid, token):
            location = position.get("location") or {}
            if not _location_is_relevant(location):
                continue

            title = position.get("name", "")
            department = position.get("department", "")
            link = position.get("url_comeet_hosted_page", "")
            for track in matching_tracks(f"{title} {department}", tracks):
                job_id = get_job_id(link, track)
                if job_id in seen:
                    continue

                description = fetch_position_description(link) or title
                location_name = location.get("name") or "N/A"
                job_dict = build_job_dict(title, company_name, location_name, description, link)
                matched.append((job_id, job_dict, track))
    return matched
