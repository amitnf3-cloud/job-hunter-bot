#!/usr/bin/env python3
"""One-off diagnostic - NOT part of the production pipeline.

Triages a user-supplied list of ~75 companies (from a shared spreadsheet)
by checking what career-page platform each one's careers link actually
runs on - Comeet, Greenhouse, Workday, or something else - before
deciding how (or whether) to add each one to the pipeline. Most of this
list looks like bespoke/custom career pages rather than one shared ATS,
so this is a data-gathering pass, not a final answer.

For each company: follows redirects, then checks both the final URL and
the raw HTML for known ATS platform fingerprints (checking HTML too,
not just the URL, because some sites embed a third-party job board via
an iframe/JS widget without changing the visible URL).
"""

import sys

import requests

USER_AGENT = "Mozilla/5.0 (compatible; JobHunterBot/1.0)"
REQUEST_TIMEOUT_SECONDS = 15

# (display name, careers URL) - pulled directly from the shared spreadsheet,
# skipping section-header rows, blank rows, and "UNILIVER" (no real link,
# just "contact Shachaf").
COMPANIES = [
    ("ארמיס - armis", "https://www.armis.com/armis-careers/"),
    ("אמרל", "https://www.amarel.net/careers-fields/projects-management/"),
    ("רפאל", "https://career.rafael.co.il/"),
    ("תעשיה אווירית", "https://campaign.adamtotal.co.il/?d=KgcZrEMhR2SSeXkj8JOtikL2ufVbLTdSmQ5bpwH7y9M%3d"),
    ("אלביט", "https://elbitsystemscareer.com/"),
    ("אינטל", "https://www.intel.com/content/www/us/en/jobs/life-at-intel.html"),
    ("Ness טכנולוגיות", "https://www.ness-tech.co.il/careers/"),
    ("שב\"כ", "https://www.shabak.gov.il/career/"),
    ("קונטרופ - controp", "https://www.controp.com/careers/"),
    ("משרד ראש הממשלה", "https://www.gov.il/he/collectors/publications?officeId=e744bba9-d17e-429f-abc3-50f7a8a55667"),
    ("פייבר - fiverr", "https://www.fiverr.com/jobs/teams"),
    ("אמדוקס - amdocs", "https://jobs.amdocs.com/careers"),
    ("Lasso security", "https://www.lasso.security/careers"),
    ("אברה - abra", "https://www.comeet.com/jobs/abra_rnd/15.007"),
    ("וויקס - wix", "https://careers.wix.com/positions"),
    ("צ'ק פוינט - check point", "https://careers.checkpoint.com/index.php?m=cpcareers&source=1035&mode=clear"),
    ("BioCatch", "https://www.biocatch.com/cybersecurity-careers"),
    ("quality-ai", "https://careers.quality-ai.com/search/"),
    ("HIBOB", "https://hibob-e360.careers.hibob.com/"),
    ("mprest", "https://mprest.com/mprest_careers/"),
    ("Taboola", "https://www.taboola.com/careers"),
    ("FINAL", "https://www.final.co.il/career/"),
    ("Nova", "https://www.novami.com/careers/working-at-nova/"),
    ("פאראגון - Paragon", "https://www.comeet.com/jobs/paragon/76.006"),
    ("דלויט - Deloitte", "https://www.deloitte.com/il/he/careers.html"),
    ("ורוניס - varonis", "https://careers.varonis.com/"),
    ("Bulwarx", "https://www.bulwarx.com/careers"),
    ("crowdstrike", "https://www.crowdstrike.com/en-us/careers/"),
    ("RISE", "https://cloudfront.risecodes.com/careers-rise/"),
    ("גב מערכות", "https://gav.co.il/jobs/"),
    ("Nextage", "https://www.nextage.co.il/careers"),
    ("PWC", "https://pwc-careersite.hunterhrms.com/"),
    ("nsKnox", "https://nsknox.net/career/"),
    ("Riskified", "https://www.riskified.com/careers/"),
    ("Stratasys", "https://careers.stratasys.com/"),
    ("קבוצת יעל - yael group", "https://yaelgroup.com/jobs/"),
    ("קומבלק - Comblack", "https://comblack.co.il/career/"),
    ("קבוצת דגל", "https://degel-ps.us/%d7%9e%d7%a9%d7%a8%d7%95%d7%aa/"),
    ("בינת תקשורת מחשבים", "https://www.bynet.co.il/career/open-positions/"),
    ("בינת מערכות תוכנה", "https://bynetsoft.co.il/careers/"),
    ("ג'ון ברייס", "https://jobs.johnbryce.co.il/jobs/"),
    ("חילן - hilan", "https://www.hilan.co.il/%D7%A7%D7%A8%D7%99%D7%99%D7%A8%D7%94/"),
    ("שטראוס", "https://www.strauss-group.co.il/career/jobs/"),
    ("תנובה", "https://www.tnuva.co.il/%D7%A7%D7%A8%D7%99%D7%99%D7%A8%D7%94/"),
    ("סודה סטרים", "https://www.pepsicojobs.com/sodastream?lang=he-IL"),
    ("כתר", "https://careers.keter.com/careers/"),
    ("בנק הפועלים", "https://www.bankhapoalim.co.il/he/jobs-site/lobby"),
    ("בנק דיסקונט", "https://www.discountbank.co.il/DB/jobs/#he/sites/CX_3001"),
    ("בנק לאומי", "https://www.leumi.co.il/he/about-leumi/Career"),
    ("בנק מזרחי טפחות", "https://www.mizrahi-tefahot.co.il/about-mizrahi-tefahot-he/career/open-jobs/"),
    ("דניה סיבוס - denya group", "https://www.denya-group.com/job_type/all/"),
    ("קבוצת אשטרום", "https://www.ashtrom.co.il/career"),
    ("אלקטרה", "https://www.electra.co.il/career/%D7%9E%D7%A9%D7%A8%D7%95%D7%AA"),
    ("תדהר", "https://tidhar.co.il/careers/"),
    ("גאודע", "https://geoda.co.il/%D7%93%D7%A8%D7%95%D7%A9%D7%99%D7%9D/"),
    ("כאל - Cal", "https://www.cal-online.co.il/about/jobs/"),
    ("ביטוח ישיר", "https://www.555.co.il/about/career.html"),
    ("הראל ביטוח", "https://tech.harel-group.co.il/"),
    ("הפניקס", "https://www.fnx.co.il/career/"),
    ("בזק", "https://www.bezeq.co.il/career_new/"),
    ("Yes", "https://career.yes.co.il/"),
    ("כלמוביל", "https://www.colmobil.co.il/career-in-colmobil/"),
    ("hertz", "https://www.hertz.co.il/he/Careerhertz/.aspx"),
    ("נטפים", "https://www.netafim.com/en/career/"),
    ("חשמל ישיר", "https://yashir-group.co.il/jobs/"),
    ("עמיעד מערכות מים", "https://he.amiad.com/%D7%9E%D7%A9%D7%A8%D7%95%D7%AA/"),
    ("חברת חשמל", "https://www.iec.co.il/content/career/lobbies/lobby"),
    ("קבוצת אברהם", "https://www.abraham.travel/jobs/"),
    ("ישרוטל", "https://www.isrotel.co.il/careers/"),
    ("שטרק את שטרק רו\"ח", "https://www.starkcpa.com/%D7%A7%D7%A8%D7%99%D7%99%D7%A8%D7%94-2/"),
    ("הרצוג פוקס נאמן", "https://herzoglaw.co.il/he/careers/"),
    ("השומר החדש", "https://www.hashomer.org.il/%D7%93%D7%A8%D7%95%D7%A9%D7%99%D7%9D-%D7%97%D7%93%D7%A9/"),
    ("בית אקשטיין", "https://b-e.org.il/%D7%A7%D7%A8%D7%99%D7%99%D7%A8%D7%94/%D7%97%D7%99%D7%A4%D7%95%D7%A9-%D7%9E%D7%A9%D7%A8%D7%95%D7%AA/"),
    ("עמותת אלו\"ט", "https://alut.org.il/joblist/"),
    ("עמותת מל\"י", "https://www.mally.org.il/jobs/"),
]

# (platform label, [substrings to look for in the final URL or raw HTML])
PLATFORM_SIGNATURES = [
    ("Comeet", ["comeet.co", "comeet.com", "company_data"]),
    ("Greenhouse", ["greenhouse.io", "boards-api.greenhouse"]),
    ("Workday", ["myworkdayjobs.com", "wday/cxs"]),
    ("Lever", ["jobs.lever.co"]),
    ("SmartRecruiters", ["smartrecruiters.com"]),
    ("iCIMS", ["icims.com"]),
    ("Taleo", ["taleo.net"]),
    ("SuccessFactors", ["successfactors.com", "sapsf.com"]),
    ("Workable", ["workable.com"]),
    ("JazzHR", ["jazz.co", "applytojob.com"]),
    ("Breezy", ["breezy.hr"]),
    ("Recruitee", ["recruitee.com"]),
    ("HunterHRMS", ["hunterhrms.com"]),
    ("ComeetWhiteLabel-or-custom-IL-HR-SaaS", ["lobbies/lobby", "/sites/cx_"]),
]


def detect_platform(final_url, html):
    haystacks = [final_url.lower(), html.lower()]
    for label, needles in PLATFORM_SIGNATURES:
        for needle in needles:
            if any(needle in haystack for haystack in haystacks):
                return label
    return None


def main():
    results = []
    for name, url in COMPANIES:
        try:
            response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
            status = response.status_code
            final_url = response.url
            html = response.text
            platform = detect_platform(final_url, html)
        except requests.RequestException as exc:
            status = None
            final_url = None
            platform = None
            html = ""
            error = str(exc)[:150]
            print(f"[FAILED] {name} ({url}) -> {error}")
            results.append((name, url, "FAILED", None))
            continue

        print(f"[{status}] {name} -> platform={platform or 'UNKNOWN/custom'}  final_url={final_url}")
        results.append((name, url, platform or "UNKNOWN/custom", final_url))

    print("\n" + "=" * 80)
    print("SUMMARY BY PLATFORM")
    print("=" * 80)
    by_platform = {}
    for name, url, platform, final_url in results:
        by_platform.setdefault(platform, []).append(name)
    for platform, names in sorted(by_platform.items(), key=lambda kv: -len(kv[1])):
        print(f"\n{platform} ({len(names)}):")
        for n in names:
            print(f"  - {n}")


if __name__ == "__main__":
    sys.exit(main())
