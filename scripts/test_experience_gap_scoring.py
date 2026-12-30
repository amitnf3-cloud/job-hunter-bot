#!/usr/bin/env python3
"""One-off diagnostic - NOT part of the production pipeline.

Tests the updated SYSTEM_PROMPT's experience-gap weighting:
  1. A recreation of the קבוצת יעל (Yael Group) BI Analyst case that
     triggered this change: requires 6+ years, resume shows ~1 year (6x
     gap) - should score 5 or below.
  2. A hypothetical posting requiring 2-3 years - resume shows ~1 year
     (2x-3x gap), SAME field (data analysis) - should NOT be
     significantly capped, since the candidate considers this a
     realistic, competitive application.
  3. Domain-mismatch case (the follow-up fix): a Project Manager posting
     wanting "2+ years of project management experience" scored against
     the SOC analyst resume, which has ~1-2 years of professional
     experience but ZERO of it in project management. The numeric gap
     is small (if counted as bare "years of experience"), but there is
     no real PM experience to bridge from - expect this flagged plainly
     as a mismatch, not waved through as a small/bridgeable gap.
  4. Contrast case: the SAME Project Manager posting as #3, scored
     against the project_manager resume instead - which DOES show real
     (if junior) operations/process-coordination experience. Expect
     this NOT to be penalized the way #3 is, since the candidate has
     genuine, if limited, experience in the actual required field.

Safe to delete once the scoring behavior is confirmed.
"""

import json
import os
import sys
from pathlib import Path

import anthropic

from score_job import score_job

RESUME_PATH = Path(__file__).resolve().parent.parent / "resumes" / "data_analyst_resume.local.txt"
SOC_RESUME_PATH = Path(__file__).resolve().parent.parent / "resumes" / "soc_analyst_resume.local.txt"
PM_RESUME_PATH = Path(__file__).resolve().parent.parent / "resumes" / "project_manager_resume.local.txt"

LARGE_GAP_JOB = {
    "title": "BI Analyst",
    "company_name": "קבוצת יעל",
    "location": "Jerusalem, Israel",
    "description": (
        "We are looking for a BI Analyst with 6+ years of experience to "
        "join our data team. Responsibilities include building dashboards "
        "in Power BI and Tableau, writing complex SQL queries, and "
        "presenting insights to senior stakeholders. Requirements: 6+ "
        "years of experience in BI/data analysis, strong SQL skills, "
        "experience with Power BI and/or Tableau, excellent communication "
        "skills."
    ),
}

SMALL_GAP_JOB = {
    "title": "Data Analyst",
    "company_name": "Example Analytics Co",
    "location": "Tel Aviv, Israel",
    "description": (
        "We are looking for a Data Analyst with 2-3 years of experience "
        "to join our growing analytics team. Responsibilities include "
        "building dashboards in Power BI, writing SQL queries against our "
        "data warehouse, and collaborating with cross-functional teams to "
        "turn data into actionable insights. Requirements: 2-3 years of "
        "experience in data analysis, strong SQL skills, experience with "
        "Power BI or similar BI tools."
    ),
}

PROJECT_MANAGER_JOB = {
    "title": "Project Manager",
    "company_name": "Example Projects Co",
    "location": "Tel Aviv, Israel",
    "description": (
        "We are looking for a Project Manager with 2+ years of project "
        "management experience to join our operations team. "
        "Responsibilities include planning and tracking project "
        "timelines, coordinating across teams, managing stakeholder "
        "communication, and driving projects to completion. Requirements: "
        "2+ years of project management experience, strong organizational "
        "and communication skills, experience with MS Project or similar "
        "PM tools."
    ),
}


def main():
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        sys.exit("ERROR: ANTHROPIC_API_KEY environment variable is not set.")

    resume_text = RESUME_PATH.read_text(encoding="utf-8")
    soc_resume_text = SOC_RESUME_PATH.read_text(encoding="utf-8")
    pm_resume_text = PM_RESUME_PATH.read_text(encoding="utf-8")
    client = anthropic.Anthropic()

    print("=== Case 1: Large gap (6+ years required vs ~1 year actual, ~6x) ===")
    print("Expect: score capped at 5 or below, gap mentioned prominently.\n")
    result = score_job(LARGE_GAP_JOB, resume_text, client)
    print(json.dumps(result, indent=2))

    print("\n=== Case 2: Small gap, SAME field (2-3 years required vs ~1 year actual data-analysis experience) ===")
    print("Expect: NOT significantly capped, judged mainly on skills fit.\n")
    result = score_job(SMALL_GAP_JOB, resume_text, client)
    print(json.dumps(result, indent=2))

    print("\n=== Case 3: Small numeric gap, ZERO domain experience (PM posting vs SOC analyst resume) ===")
    print("Expect: flagged as a real mismatch (no PM experience to bridge from), score meaningfully lowered.\n")
    result = score_job(PROJECT_MANAGER_JOB, soc_resume_text, client)
    print(json.dumps(result, indent=2))

    print("\n=== Case 4: Contrast - SAME PM posting, resume WITH real (junior) PM-adjacent experience ===")
    print("Expect: NOT penalized the way Case 3 is - genuine field experience, even if junior, bridges the gap.\n")
    result = score_job(PROJECT_MANAGER_JOB, pm_resume_text, client)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
