#!/usr/bin/env python3
"""Score a single job posting against a resume using the Claude API.

Given a job's title/company/description and a resume's text, asks Claude to
rate the fit from 1-10 with a short reason. No search, no dedup, no email
yet - just the scoring piece, so it can be tested on its own with a sample
job before it's wired into the real pipeline.
"""

import json
import os
import sys
import time
from pathlib import Path

import anthropic
from dotenv import load_dotenv

load_dotenv()  # loads .env into the environment for local runs, if present

MODEL = "claude-sonnet-5"

# Anthropic's API occasionally returns a transient 529 "overloaded" error
# with no fault on our end - retry a few times with backoff rather than
# letting one flaky request kill the whole scoring run.
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 5


class ScoringTruncatedError(Exception):
    """Raised when the model's response was cut off before completion
    (stop_reason != "end_turn"), so the JSON it emitted can't be trusted
    to parse - e.g. hitting max_tokens mid-response. The caller should
    treat this as "this one job failed to score", not a reason to crash
    the whole run."""

SCORE_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {
            "type": "integer",
            "description": "Fit score from 1 (poor fit) to 10 (excellent fit)",
        },
        "reason": {
            "type": "string",
            "description": "One or two sentence explanation for the score",
        },
        "location": {
            "type": ["string", "null"],
            "description": (
                "The job's actual work location (city/area, and remote/hybrid "
                "if stated), extracted from the job posting text. Null if the "
                "posting doesn't state a location."
            ),
        },
        "company_name": {
            "type": ["string", "null"],
            "description": (
                "The hiring company's name, extracted from the job posting "
                "text. Null if it isn't stated."
            ),
        },
        "company_description": {
            "type": ["string", "null"],
            "description": (
                "A brief (one or two sentence) summary of the company, but "
                "ONLY if the job posting includes an actual 'About us' / "
                "company-description section. Null if no such section is "
                "present - do not guess or infer a company description from "
                "the company name alone."
            ),
        },
    },
    "required": ["score", "reason", "location", "company_name", "company_description"],
    "additionalProperties": False,
}


SYSTEM_PROMPT = (
    "You score how well a job posting matches a candidate's resume, "
    "and extract a few structured details from the posting. "
    "Score from 1 (poor fit) to 10 (excellent fit), and give a short, "
    "specific reason. Base the score only on the resume and job "
    "description provided - do not assume unstated qualifications. "
    "Weigh seniority/experience-level fit alongside skills/tools "
    "overlap - but be careful not to over-penalize realistic, "
    "bridgeable experience gaps WITHIN a field the candidate already "
    "has real, hands-on experience in. "
    "First, check domain relevance: does the resume show any genuine "
    "hands-on experience in the SPECIFIC field/discipline the posting "
    "requires (e.g., project management, cybersecurity, data analysis) "
    "- not just years of professional experience in general? If the "
    "candidate has ZERO real experience in that specific required "
    "field, this is a domain mismatch regardless of how small the "
    "posting's stated years requirement is. For example, a posting "
    "wanting '2+ years of project management experience' against a "
    "resume showing 2 years of experience in an unrelated field with "
    "no project-management experience at all is NOT a small, "
    "bridgeable gap just because the numbers happen to match - it's a "
    "real mismatch, since there is no actual field experience to "
    "bridge from. Say this plainly in the reason, judge the score "
    "mainly on transferable skills rather than treating it as a "
    "near-miss, and do not let the matching numeric years alone push "
    "the score up. "
    "Only once the candidate DOES have some genuine experience in the "
    "required field, apply this years-of-experience tolerance - a "
    "FLAT cap, not one that scales up with the candidate's exact years "
    "of real experience: a posting requiring up to about 3 years of "
    "experience in that field is a normal, competitive application "
    "whether the candidate's own real experience in that field is "
    "close to 1 year or 2 years - do NOT cap the score for this alone, "
    "judge it mainly on skills/tools fit, and don't mention this gap "
    "as a weakness at all. A posting requiring clearly more than about "
    "3 years is too big a jump for that level of real experience and "
    "should score 4 or below; a gap involving an explicitly senior/8+ "
    "years requirement against a resume showing ~1-2 years or less is "
    "a severe mismatch - cap the score at 3 or below. Scores exist to "
    "decide what reaches the candidate's daily digest: "
    "min_score_to_include in config.yaml is 5, so ANYTHING meant to be "
    "excluded must score strictly below that (4 or lower) - a 5 still "
    "gets included, so never use 5 itself as 'the low score' for a "
    "gap that should be excluded. If the experience gap materially "
    "affected the score, say so directly in the reason (e.g., "
    "'requires 6+ years, resume shows ~1-2 years') rather than as a "
    "minor caveat. "
    "Also extract: the job's actual work location (city/area, and "
    "remote/hybrid if stated) and the hiring company's name, both "
    "read directly from the job posting text (use null if not "
    "stated - do not guess). Also extract a brief one-or-two "
    "sentence company_description, but ONLY if the posting contains "
    "an actual 'About us' or company-description section - if there "
    "is no such section, return null rather than inferring one from "
    "the company name."
)


def build_job_summary(job: dict) -> str:
    return (
        f"Title: {job.get('title', 'N/A')}\n"
        f"Company: {job.get('company_name', 'N/A')}\n"
        f"Location: {job.get('location', 'N/A')}\n"
        f"Description: {job.get('description', 'N/A')}"
    )


def score_job(job: dict, resume_text: str, client: anthropic.Anthropic) -> dict:
    """Return a dict with score/reason plus location, company_name, and
    company_description extracted from the job posting text, for how well
    the job fits the resume."""
    job_summary = build_job_summary(job)

    for attempt in range(MAX_RETRIES + 1):
        try:
            response = client.messages.create(
                model=MODEL,
                # 1024 was too tight a ceiling for this structured response
                # (score/reason/location/company_name/company_description) -
                # a 2026-12-30 production run hit max_tokens mid-response,
                # truncating the JSON and crashing json.loads(). Raised well
                # above any response we've seen so stop_reason=="max_tokens"
                # becomes the rare exception rather than routine.
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                output_config={"format": {"type": "json_schema", "schema": SCORE_SCHEMA}},
                messages=[
                    {
                        "role": "user",
                        "content": f"RESUME:\n{resume_text}\n\nJOB POSTING:\n{job_summary}",
                    }
                ],
            )
            break
        except anthropic.OverloadedError:
            if attempt == MAX_RETRIES:
                raise
            time.sleep(RETRY_BACKOFF_SECONDS * (2**attempt))

    if response.stop_reason != "end_turn":
        raise ScoringTruncatedError(
            f"response stopped early (stop_reason={response.stop_reason!r}) - "
            "output is likely truncated and not valid JSON"
        )

    text = next(block.text for block in response.content if block.type == "text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ScoringTruncatedError(f"response was not valid JSON: {exc}") from exc


def main():
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        sys.exit("ERROR: ANTHROPIC_API_KEY environment variable is not set.")

    resume_path = Path(__file__).resolve().parent.parent / "resumes" / "data_analyst_resume.local.txt"
    resume_text = resume_path.read_text(encoding="utf-8")

    sample_job = {
        "title": "Business Intelligence Analyst",
        "company_name": "Example Corp",
        "location": "Tel Aviv, Israel",
        "description": (
            "We're looking for a BI Analyst to build dashboards in Power BI and "
            "Tableau, write complex SQL queries, and work with cross-functional "
            "teams to turn data into actionable insights. Splunk experience a plus."
        ),
    }

    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    result = score_job(sample_job, resume_text, client)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
