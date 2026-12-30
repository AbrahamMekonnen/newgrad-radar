#!/usr/bin/env python3
"""Social work jobs for bachelor's-level (BSW) applicants.

Reuses the tech board's source adapters (Workday, Greenhouse, Adzuna, USAJOBS)
with social work searches, keeps the jobs a BSW can apply to, and writes them to
the same `jobs` table with job_field = 'social_work'.

    python social_work.py --dry-run          # fetch + filter, write nothing
    python social_work.py --dry-run --json out.json
    python social_work.py                    # daily run
"""

import argparse
import hashlib
import html
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import requests

from companies import generate_company_slug
from db import is_us_location
from sources.adzuna import fetch_adzuna
from sources.employer_feeds import FEEDS
from sources.greenhouse import fetch_greenhouse
from sources.usajobs import fetch_usajobs
from sources.workday import WorkdayConfig

FIELD = "social_work"
MAX_YEARS = 3           # skip jobs asking for more experience than this
MAX_AGE_DAYS = 60       # skip postings older than this
MAX_AGE_DIRECT = 180    # employers' own feeds only list jobs that are still open
STALE_DAYS = 14         # close a job no source has shown for this long
DELETE_CLOSED_DAYS = 30 # delete closed jobs nobody saved after this long

# (config, home state used when a listing names only a facility)
WORKDAY_EMPLOYERS = [
    (WorkdayConfig("carilionclinic", 12, "carilionclinic", "Carilion Clinic", "External_Careers"), "VA"),
    (WorkdayConfig("sentara", 1, "sentara", "Sentara Health", "SCS"), "VA"),
    (WorkdayConfig("wvumedicine", 1, "wvumedicine", "WVU Medicine", "WVUH"), "WV"),
    (WorkdayConfig("centene", 5, "centene", "Centene", "Centene_External"), None),
    (WorkdayConfig("caresource", 1, "caresource", "CareSource", "CareSource"), None),
    (WorkdayConfig("centerstone", 5, "centerstone", "Centerstone", "CenterstoneCareers"), None),
    (WorkdayConfig("nationwidechildrens", 5, "nationwidechildrens", "Nationwide Children's Hospital", "nchcareers"), "OH"),
    (WorkdayConfig("promedica", 12, "promedica", "ProMedica", "External_Careers"), None),
    (WorkdayConfig("brownhealth", 12, "brownhealth", "Brown University Health", "External_Careers"), None),
    (WorkdayConfig("rochester", 5, "rochester", "University of Rochester", "UR_Staff"), "NY"),
    (WorkdayConfig("huntingtonhospital", 5, "huntingtonhospital", "Huntington Hospital", "huntingtonhospitalcareers"), "CA"),
    (WorkdayConfig("spectrumhealth", 5, "spectrumhealth", "Corewell Health", "CorewellHealthCareers"), "MI"),
    (WorkdayConfig("methodisthealthsystem", 1, "methodisthealthsystem", "Methodist Health System", "MHS_Careers"), "TX"),
    (WorkdayConfig("opportunityalliance", 1, "opportunityalliance", "The Opportunity Alliance", "Careers"), "ME"),
    (WorkdayConfig("sevencounties", 5, "sevencounties", "Seven Counties Services", "SevenCountiesCareers"), "KY"),
    (WorkdayConfig("catalight", 1, "catalight", "Catalight", "Catalight"), None),
    (WorkdayConfig("arkansasprovidercoalition", 503, "arkansasprovidercoalition", "Arkansas Provider Coalition", "arkansasprovidercoalitioncareers"), "AR"),
]
WORKDAY_SEARCHES = ["social worker", "case manager"]
WORKDAY_PAUSE = 5        # seconds between Workday requests, all employers together
WORKDAY_MAX_REFUSALS = 4 # after this many "too many requests" answers, leave Workday alone until tomorrow

GREENHOUSE_EMPLOYERS = {
    "housingplus": "HousingPlus",
    "careerteam": "Career Team",
    "eliotcommunityhumanservices": "Eliot Community Human Services",
    "centerforemploymentopportunities": "Center for Employment Opportunities",
    "ennoblecare": "Ennoble Care",
    "larkinstreetyouthservices": "Larkin Street Youth Services",
    "westcoastchildrensclinic": "WestCoast Children's Clinic",
    "upwardhealth": "Upward Health",
    "waymark": "Waymark",
    "crestwoodcareers": "Crestwood Behavioral Health",
    "lighthousebehavioralhealthsolutions": "Lighthouse Behavioral Health Solutions",
    "strivehealth": "Strive Health",
    "aspirehealthalliance": "Aspire Health Alliance",
    "fronteracare": "FronteraCare",
}

# (hiring system, employer token, name)
FEED_EMPLOYERS = [
    ("lever", "wr", "World Relief"),
    ("lever", "coloradocoalition", "Colorado Coalition for the Homeless"),
    ("lever", "glide", "GLIDE"),
    ("lever", "advocate", "Advocate"),
    ("ashby", "vynca", "Vynca"),
    ("ashby", "sailorhealth", "Sailor Health"),
    ("ashby", "fira-health", "Adaptive Home Health"),
    ("ashby", "abby-care", "Abby Care"),
    ("ashby", "miramace", "Mira Mace"),
    ("smartrecruiters", "STJOSEPHCENTER", "St. Joseph Center"),
    ("smartrecruiters", "dungarvin", "Dungarvin"),
    ("smartrecruiters", "PositiveCare1", "Positive Care"),
    ("smartrecruiters", "HumanServiceAgency", "Human Service Agency"),
    ("breezyhr", "compass-family-services", "Compass Family Services"),
    ("breezyhr", "kitsap-community-resources", "Kitsap Community Resources"),
    ("breezyhr", "community-partners-in-action", "Community Partners in Action"),
    ("bamboohr", "violenceinterventionprogram", "Violence Intervention Program"),
]
DIRECT_SOURCES = {"greenhouse", *FEEDS}  # these list every open job, so a missing job is a closed job

# Adzuna covers the rest of the country (free tier: 1,000 calls a month; this
# makes at most 20 a day, which leaves room for the tech board's 10).
ADZUNA_SEARCHES = [  # (words, place)
    ("BSW", None), ("social worker bachelor", None), ("case manager social work", None),
    ("care coordinator social work", None), ("foster care case manager", None),
    ("victim advocate", None), ("housing case manager", None),
    ("social worker", "Virginia"), ("case manager", "Virginia"), ("family services specialist", "Virginia"),
]
USAJOBS_SEARCHES = ["social services", "victim advocate", "family advocacy", "case manager", "human services",
                    "care coordinator", "family support", "outreach specialist"]

# --- Which titles are social work ------------------------------------------
CATEGORIES = [
    ("sw_children", r"child|foster|adopt|permanency|youth|famil|school|juvenile|parent|early intervention|head start|kinship|pediatric"),
    ("sw_crisis", r"victim|advocate|domestic violence|crisis|survivor|sexual assault|shelter"),
    ("sw_housing", r"hous|homeless|resettle|refugee|reentry|re-entry|resident services|eviction"),
    ("sw_behavioral", r"behavioral|mental health|substance|recovery|addiction|psychiatric|peer"),
    ("sw_aging", r"aging|older adult|senior services|geriatric|hospice|disabilit|developmental|long.term|ltss|duals|nursing (home|facility)"),
    ("sw_healthcare", r"medical|hospital|discharge|patient|health|care (coordinat|manag|navigat)|clinic|dialysis|inpatient|emergency"),
]
TITLE_OK = re.compile(
    r"social work|\bbsw\b|\blbsw\b|social service|human service|case ?(manag|work)|care (coordinator|navigator|manager)"
    r"|service coordinator|support coordinator|foster|adoption|permanency|child (welfare|protective)|family (support|service|advoca|preservation|specialist)"
    r"|victim|advocate|crisis|(housing|shelter|homeless|resettlement|reentry|re-entry).{0,25}(specialist|coordinator|navigator|manager|worker)"
    r"|(discharge|transition).{0,15}(planner|coordinator)|community (outreach|support|health worker)|outreach (worker|specialist)"
    r"|(eligibility|benefits program).{0,12}(worker|specialist)|resident services|protective services|patient navigator|intake (specialist|coordinator|worker)",
    re.I)
TITLE_NO = re.compile(
    r"\b(rn|r\.n\.|lpn|lvn|lpt|cna|bsn|nurse|nursing|np|physician|doctor|md|pharmac\w*|therapist|therapy|counselor|psycholog\w*|psychiatrist)\b"
    r"|\bl?l?msw\b|master'?s|independent(ly)? licensed|\b(lcsw|licsw|lmsw|lcsw-c|lgsw|lisw|lsw-c|lpc|lmft|lmhc|lcpc)\b|licensed clinical|clinical social work"
    r"|\b(senior|sr\.?|lead|supervisor|director|manager of|manager, social work|worker, manager|coordinator, manager|vice president|vp|head of|chief|principal|president)\b(?! services| center| living| housing)"
    r"|\b(intern|internship|practicum|fellow|volunteer|student)\b"
    r"|personal injury|claims|legal|attorney|paralegal|litigation|software|engineer|developer|data |ai training|sales|marketing|account(ing|ant)|insurance agent"
    r"|billing|coder|coding|revenue|product|loan|mortgage|crisis communications|patient advocate.{0,20}(call|billing)|security officer|food service|quality assurance|assistant professor|faculty", re.I)
BSW_TITLE = re.compile(r"\bbsw\b|\blbsw\b|bachelor", re.I)

MASTERS = re.compile(r"\bmsw\b|master'?s?’?s?\s+(of|in|degree|level|prepared)|graduate degree|\blcsw\b|\blicsw\b|\blmsw\b", re.I)
BACHELORS = re.compile(r"\bbsw\b|\blbsw\b|bachelor|baccalaureate|\bb\.?s\.?w\b|\bba/bs\b|\bbs/ba\b|four.year degree|undergraduate degree", re.I)
NO_DEGREE = re.compile(r"high school (diploma|graduate)|\bged\b|associate'?s?’?s? degree", re.I)
LICENSE = re.compile(r"\blicensed social worker|\blbsw\b|\blsw\b|\blicensed (bachelor|social work)|\bsocial work(er)?s? licen[sc]", re.I)
LICENSE_SOFT = re.compile(r"(preferred|not required|within \d+|eligible|obtain|a plus)", re.I)
YEARS = re.compile(r"(\d{1,2}|one|two|three|four|five|six|seven|eight|ten)\s*(?:\(\d+\)\s*)?(?:\+|plus|or more|to \d+|\s*[-–]\s*\d+)?\s*(?:\(?\+?\)?\s*)?years?[’'`]?\s*(?:of\s+)?(?:[\w/,&-]+\s+){0,7}?experience", re.I)
WORDS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten".split())}
NURSE_ONLY = re.compile(r"\b(registered nurse|r\.?n\.? licen[sc]e|licensed (as a )?(rn|registered nurse)|nursing degree|bsn)\b", re.I)
EXCLUDED_PLACE = re.compile(r"harrisonburg|rockingham memorial|rockingham county.*(virginia|\bva\b)", re.I)

STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO", "connecticut": "CT",
    "delaware": "DE", "district of columbia": "DC", "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE",
    "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY", "north carolina": "NC",
    "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI",
    "south carolina": "SC", "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT",
    "west virginia": "WV", "virginia": "VA", "washington": "WA", "wisconsin": "WI", "wyoming": "WY",
}
ABBR = re.compile(r"\b(" + "|".join(sorted(set(STATES.values()))) + r")\b")


def strip_html(text: str) -> str:
    text = html.unescape(html.unescape(text or ""))
    text = re.sub(r"<(br|/p|/li|/div|/h\d)[^>]*>", "\n", text, flags=re.I)
    return re.sub(r"[ \t\xa0]+", " ", re.sub(r"<[^>]+>", " ", text)).strip()


def title_matches(title: str) -> bool:
    if not TITLE_OK.search(title):
        return False
    # "Clinical Social Worker, BSW" is a bachelor's job despite the word "clinical".
    # and "BSW or MSW" is open to both.
    probe = re.sub(r"clinical (?=social work)|\bl?msw\b|master'?s", "", title, flags=re.I) if BSW_TITLE.search(title) else title
    return not TITLE_NO.search(probe)


def categories(title: str, employer: str = "") -> list[str]:
    found = [key for key, pattern in CATEGORIES if re.search(pattern, title, re.I)]
    if not found and re.search(r"hospital|health|clinic|medical", employer, re.I):
        found = ["sw_healthcare"]
    return ["social_work", *(found[:2] or ["sw_community"])]


def years_required(text: str) -> Optional[int]:
    """Lowest number of years asked for; None when the posting gives none."""
    values = []
    for m in YEARS.finditer(text):
        after = text[m.end():m.end() + 40].lower()
        if "preferred" in after or "preferred" in m.group(0).lower():
            continue
        raw = m.group(1).lower()
        n = WORDS.get(raw, int(raw) if raw.isdigit() else None)
        if n is not None and n <= 15:
            values.append(n)
    return min(values) if values else None


def assess(title: str, text: str) -> Optional[dict]:
    """Can a new BSW apply? None = no. Otherwise the badges to show."""
    if NURSE_ONLY.search(text) and not re.search(r"social work|human services|bsw", text, re.I):
        return None
    bachelors = bool(BSW_TITLE.search(title) or BACHELORS.search(text))
    if not bachelors and MASTERS.search(text):
        return None
    years = years_required(text)
    if years is not None and years > MAX_YEARS:
        return None
    badges = []
    if bachelors:
        badges.append("bachelors_ok")
    elif text and NO_DEGREE.search(text):
        badges.append("no_degree_needed")
    else:
        badges.append("check_degree")
    for m in LICENSE.finditer(f"{title}\n{text}"):
        around = f"{title}\n{text}"[max(0, m.start() - 60):m.end() + 60]
        if not LICENSE_SOFT.search(around):
            badges.append("license_needed")
            break
    if years is not None:
        badges.append(f"years_{years}")
    return {"badges": badges, "years": years}


def pay_from_text(text: str) -> tuple[Optional[str], Optional[int], Optional[int]]:
    """Pay range as written, plus yearly numbers for sorting (hourly x 2,080)."""
    for m in re.finditer(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*(k)?\D{1,25}?\$\s?(\d[\d,]*(?:\.\d+)?)\s*(k)?", text, re.I):
        lo, hi = (float(v.replace(",", "")) * (1000 if k else 1) for v, k in ((m.group(1), m.group(2)), (m.group(3), m.group(4))))
        if lo > hi:
            continue
        if 10 <= lo <= 90 and hi <= 120:
            return (f"${lo:,.2f}–${hi:,.2f} an hour" if hi > lo else f"${lo:,.2f} an hour"), round(lo * 2080), round(hi * 2080)
        if 20000 <= lo <= 160000 and hi <= 250000:
            return (f"${lo:,.0f}–${hi:,.0f} a year" if hi > lo else f"${lo:,.0f} a year"), round(lo), round(hi)
    return None, None, None


def clean_location(raw: str, home_state: Optional[str]) -> tuple[str, bool]:
    raw = re.sub(r"\s+", " ", raw or "").strip()
    # "Lynn, Massachusetts" -> "Lynn, MA"; "Fort Riley, Kansas, Kansas" -> "Fort Riley, KS"
    raw = re.sub(r",\s*United States( of America)?$", "", raw)
    for name in sorted(STATES, key=len, reverse=True):
        raw = re.sub(rf",\s*{name}(\s*,\s*{name})*(?=\s*(;|,|$))", f", {STATES[name]}", raw, flags=re.I)
    raw = re.sub(r"(, [A-Z]{2})(?:\1)+\b", r"\1", raw)  # "San Jose, CA, CA"
    remote = bool(re.search(r"remote|work from home|telework", raw, re.I))
    lower = raw.lower()
    if raw.lower() in STATES:
        return f"{raw}, {STATES[raw.lower()]}", remote
    if not ABBR.search(raw):
        # Longest names first so "West Virginia" wins over "Virginia".
        state = next((STATES[n] for n in sorted(STATES, key=len, reverse=True) if re.search(rf"\b{n}\b", lower)), None) or home_state
        if state:
            raw = f"{raw}, {state}" if raw else state
    # Normalise "Remote-IL" / "Roanoke VA" to ", ST", which the state filter reads.
    m = ABBR.search(raw)
    if m and f", {m.group(1)}" not in raw:
        raw = f"{raw}, {m.group(1)}"
    return raw or ("Remote" if remote else "See posting"), remote


def make_job(company: str, title: str, location: str, url: str, source: str, posted: Optional[str], text: str,
             home_state: Optional[str] = None, remote: bool = False, pay=None) -> Optional[dict]:
    title = re.sub(r"\s+", " ", strip_html(title)).strip()
    if not (title and url.startswith("http") and title_matches(title)):
        return None
    if EXCLUDED_PLACE.search(location or "") or not is_us_location(location) or re.search(r"\bguam\b", location or "", re.I):
        return None
    fit = assess(title, text)
    if fit is None:
        return None
    if posted and posted[:10] < (date.today() - timedelta(days=MAX_AGE_DIRECT if source in DIRECT_SOURCES else MAX_AGE_DAYS)).isoformat():
        return None
    loc, loc_remote = clean_location(location, home_state)
    remote = remote or loc_remote or bool(re.search(r"\bremote\b", title, re.I))
    slug = generate_company_slug(company) or "unknown-employer"
    salary_text, lo, hi = pay or pay_from_text(text)
    return {
        "id": "sw_" + hashlib.md5(f"{slug}|{title}|{url.split('?')[0]}".encode()).hexdigest()[:12],
        "company_slug": slug, "company_name": company, "title": title, "location": loc,
        "url": url, "apply_url": url, "tier": "other", "source": source,
        "posted": (posted or date.today().isoformat())[:10],
        "role_types": categories(title, company), "badges": fit["badges"],
        "work_modes": ["remote"] if remote else [],
        "salary_text": salary_text, "salary_min": lo, "salary_max": hi,
        "experience_level": "entry_level", "job_field": FIELD,
    }


# --- Sources ----------------------------------------------------------------

def workday_url(cfg: WorkdayConfig, path: str) -> str:
    return f"https://{cfg.subdomain}.wd{cfg.datacenter}.myworkdayjobs.com/en-US/{cfg.site}{path}"


class WorkdayBusy(Exception):
    """Workday asked us to slow down."""


_refusals = 0


def workday_request(method: str, url: str, **kwargs) -> dict:
    """One paced request. Workday limits callers across all employers, so a 429
    means wait, and repeated 429s mean stop for the day."""
    global _refusals
    if _refusals >= WORKDAY_MAX_REFUSALS:
        raise WorkdayBusy
    time.sleep(WORKDAY_PAUSE)
    r = requests.request(method, url, timeout=30, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"}, **kwargs)
    if r.status_code == 429:
        _refusals += 1
        wait = r.headers.get("Retry-After", "")
        time.sleep(min(int(wait), 120) if wait.isdigit() else 45)
        raise WorkdayBusy
    r.raise_for_status()
    return r.json()


def workday_api(cfg: WorkdayConfig) -> str:
    return f"https://{cfg.subdomain}.wd{cfg.datacenter}.myworkdayjobs.com/wday/cxs/{cfg.tenant}/{cfg.site}"


def too_old(posted_text: str) -> bool:
    m = re.search(r"(\d+)\+? days? ago", posted_text or "", re.I)
    return bool(m and int(m.group(1)) > MAX_AGE_DAYS)


def from_workday(entry, known: dict) -> tuple[str, bool, list[dict]]:
    """One employer. `known` maps url -> stored row, so unchanged jobs skip the detail call."""
    cfg, state = entry
    raw: dict[str, dict] = {}
    complete = True
    for search in WORKDAY_SEARCHES:
        try:
            page = workday_request("POST", f"{workday_api(cfg)}/jobs",
                                   json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": search})
        except (WorkdayBusy, requests.RequestException, ValueError):
            complete = False
            continue
        for job in page.get("jobPostings") or []:
            if job.get("externalPath"):
                raw.setdefault(job["externalPath"], job)
    out = []
    for path, job in raw.items():
        if not title_matches(job.get("title") or "") or too_old(job.get("postedOn") or ""):
            continue
        url = workday_url(cfg, path)
        if url in known:
            out.append(known[url])
            continue
        try:
            info = workday_request("GET", f"{workday_api(cfg)}{path}").get("jobPostingInfo") or {}
        except (WorkdayBusy, requests.RequestException, ValueError):
            info = {}
        if not info:  # requirements unknown: try again tomorrow rather than guess
            continue
        country = ((info.get("jobRequisitionLocation") or {}).get("country") or info.get("country") or {}).get("descriptor", "")
        if country and "united states" not in country.lower():
            continue
        location = info.get("location") or job.get("locationsText") or ""
        made = make_job(cfg.display_name, job["title"], location, url, "workday", info.get("startDate"),
                        strip_html(info.get("jobDescription", "")), state,
                        remote="remote" in str(info.get("remoteType", "")).lower())
        if made:
            out.append(made)
    return cfg.display_name, complete and bool(raw), out


def from_greenhouse(token: str, name: str) -> tuple[str, bool, list[dict]]:
    raw = fetch_greenhouse(token, name)
    out = [make_job(name, j["title"], j["location"], j["url"], "greenhouse", j.get("posted"), j.get("description") or "") for j in raw]
    return name, bool(raw), [j for j in out if j]


def from_feed(system: str, token: str, name: str, known: dict) -> tuple[str, bool, list[dict]]:
    ok, raw = FEEDS[system](token, title_matches, known)
    out = []
    for j in raw:
        if j["url"] in known:
            out.append(known[j["url"]])
        elif not j["country"] or j["country"].lower() in ("us", "usa", "united states", "united states of america"):
            out.append(make_job(name, j["title"], j["location"], j["url"], system, j["posted"], strip_html(j["description"]), remote=j["remote"]))
    return name, ok, [j for j in out if j]


def adzuna_location(job: dict) -> Optional[str]:
    """"Bedford, VA" from Adzuna's area list; None for places outside the US states."""
    area = [a for a in (job.get("area") or []) if a]
    if len(area) < 2:
        return "United States" if area else None
    state = STATES.get(area[1].lower())
    if not state:
        return None
    return f"{area[-1]}, {state}" if len(area) > 2 else area[1]


def from_adzuna() -> list[dict]:
    out = []
    for what, place in ADZUNA_SEARCHES:
        extra = {"sort_by": "date", "max_days_old": 30, **({"where": place} if place else {})}
        for j in fetch_adzuna(countries=["us"], category="social-work-jobs", what=what, max_pages=2, extra_params=extra):
            location = adzuna_location(j)
            if not location or EXCLUDED_PLACE.search(", ".join(reversed(j.get("area") or []))):
                continue
            lo, hi = j.get("salary_min"), j.get("salary_max")
            pay = (None, None, None)
            if not j.get("salary_is_predicted") and lo and hi and 20000 <= lo <= 160000:
                pay = (f"${lo:,.0f}–${hi:,.0f} a year" if hi > lo else f"${lo:,.0f} a year", round(lo), round(hi))
            out.append(make_job(j["company"] or "Employer on Adzuna", j["title"], location, j["url"], "adzuna",
                                j.get("posted"), strip_html(j.get("description", "")), pay=pay))
    return [j for j in out if j]


def from_usajobs() -> list[dict]:
    out = []
    for keywords in USAJOBS_SEARCHES:
        for j in fetch_usajobs(keywords=keywords, entry_level_only=True):
            # Federal "Social Worker" jobs require a master's degree.
            if re.search(r"\bsocial worker\b", j["title"], re.I):
                continue
            out.append(make_job(j["company"], j["title"], j["location"], j["url"], "usajobs", j.get("posted"), ""))
    return [j for j in out if j]


# --- Run --------------------------------------------------------------------

def collect(known: dict) -> tuple[list[dict], set[str]]:
    """All jobs found, and the employers whose full listing was read."""
    jobs, read = [], set()
    # Start at a different employer each day, so none is always last in line.
    shift = date.today().toordinal() * 5 % len(WORKDAY_EMPLOYERS)
    tasks = [(name, lambda t=token, n=name: from_greenhouse(t, n)) for token, name in GREENHOUSE_EMPLOYERS.items()]
    tasks += [(name, lambda s=system, t=token, n=name: from_feed(s, t, n, known)) for system, token, name in FEED_EMPLOYERS]
    tasks += [(e[0].display_name, lambda e=e: from_workday(e, known)) for e in WORKDAY_EMPLOYERS[shift:] + WORKDAY_EMPLOYERS[:shift]]
    for label, task in tasks:
        try:
            name, ok, found = task()
        except Exception as e:  # one broken employer must not stop the rest
            print(f"  {label}: ERROR {type(e).__name__}: {e}")
            continue
        print(f"  {name}: {'read' if ok else 'not fully read'}, {len(found)} kept")
        if ok:
            read.add(name)
        jobs += found
    direct = {j["company_slug"] for j in jobs}
    for label, fetch in (("Adzuna", from_adzuna), ("USAJOBS", from_usajobs)):
        try:
            found = fetch()
            # The employer's own link beats a search site's copy of the same job.
            found = [j for j in found if j["company_slug"] not in direct]
            print(f"  {label}: {len(found)} kept")
            jobs += found
        except Exception as e:
            print(f"  {label}: ERROR {type(e).__name__}: {e}")
    return dedupe(jobs), read


def dedupe(jobs: list[dict]) -> list[dict]:
    """First copy wins (employer sites come before Adzuna). Ids must be unique
    too: one repeated id makes the database reject the whole batch."""
    unique, seen = [], set()
    for job in jobs:
        place = (job["company_slug"], job["title"].lower(), job["location"].lower())
        if place in seen or job["id"] in seen:
            continue
        seen |= {place, job["id"]}
        unique.append(job)
    return unique


def save(client, jobs: list[dict], existing: dict, read: set[str]) -> None:
    from cleanup import _all_rows, protected_job_ids
    from db import upsert_jobs

    now = datetime.now(timezone.utc)
    ids = {j["id"] for j in jobs}
    new = [j for j in jobs if j["id"] not in existing]
    added, _, _ = upsert_jobs(new)
    save_failed = bool(new) and not added
    again = [i for i in ids if i in existing]
    for i in range(0, len(again), 200):
        client.table("jobs").update({"is_active": True, "updated_at": now.isoformat()}).in_("id", again[i:i + 200]).execute()

    stale = (now - timedelta(days=STALE_DAYS)).isoformat()
    gone = [r["id"] for r in existing.values() if r["is_active"] and r["id"] not in ids and (
        r["updated_at"] < stale or (r["source"] in DIRECT_SOURCES and r["company_name"] in read))]
    for i in range(0, len(gone), 200):
        client.table("jobs").update({"is_active": False, "updated_at": now.isoformat()}).in_("id", gone[i:i + 200]).execute()

    # Keep the database small: drop long-closed jobs that nobody saved or applied to.
    cutoff = (now - timedelta(days=DELETE_CLOSED_DAYS)).isoformat()
    old = [r["id"] for r in _all_rows(lambda: client.table("jobs").select("id").eq("job_field", FIELD)
                                      .eq("is_active", False).lt("updated_at", cutoff).order("id"))]
    if old:
        keep = protected_job_ids(client)
        old = [i for i in old if i not in keep]
        for i in range(0, len(old), 100):
            client.table("jobs").delete().in_("id", old[i:i + 100]).execute()
    if save_failed:
        raise RuntimeError(f"{len(new)} new jobs were found but none could be saved")
    print(f"Added {added}, still open {len(again)}, closed {len(gone)}, deleted {len(old)}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", help="also write the jobs found to this file")
    args = ap.parse_args()

    client, existing, known = None, {}, {}
    if not args.dry_run:
        from cleanup import _all_rows
        from db import get_client
        client = get_client()
        existing = {r["id"]: r for r in _all_rows(lambda: client.table("jobs").select("*").eq("job_field", FIELD).order("id"))}
        known = {r["url"]: r for r in existing.values()}
    jobs, read = collect(known)
    print(f"{len(jobs)} social work jobs from {len(read)} employers plus job boards")
    if args.json:
        with open(args.json, "w") as f:
            json.dump(jobs, f, indent=1)
    for j in jobs[:400] if args.dry_run else []:
        print(f"    {j['title'][:70]} | {j['company_name'][:30]} | {j['location'][:40]} | {j['posted']} | {','.join(j['badges'])} | {','.join(j['role_types'][1:])} | {j['salary_text'] or ''}")
    if not jobs:
        print("Nothing found: failing so the problem is visible")
        return 1
    if client:
        save(client, jobs, existing, read)
    return 0


if __name__ == "__main__":
    sys.exit(main())
