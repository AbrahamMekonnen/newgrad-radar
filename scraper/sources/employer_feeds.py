"""Public job feeds of individual employers, with full descriptions.

One function per hiring system. Each takes the employer's token and returns
(answered, jobs): answered is False when the feed could not be read, so callers
never mistake an outage for "all jobs closed".
"""

import time
from datetime import datetime, timezone
from typing import Callable, Optional

import requests

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; JobRadar/1.0)", "Accept": "application/json"}
PAUSE = 0.6


def _get(url: str, as_json: bool = True):
    time.sleep(PAUSE)
    try:
        r = requests.get(url, headers=HEADERS, timeout=25)
        r.raise_for_status()
        return r.json() if as_json else r.text
    except (requests.RequestException, ValueError) as e:
        print(f"  {url}: {type(e).__name__} {getattr(getattr(e, 'response', None), 'status_code', '')}")
        return None


def _place(*parts) -> str:
    return ", ".join(p for p in parts if p)


def lever(token: str, wanted: Callable[[str], bool], known: dict):
    data = _get(f"https://api.lever.co/v0/postings/{token}?mode=json")
    if not isinstance(data, list):
        return False, []
    jobs = []
    for j in data:
        if not wanted(j.get("text") or ""):
            continue
        lists = "\n".join(f"{x.get('text', '')}\n{x.get('content', '')}" for x in j.get("lists") or [])
        created = j.get("createdAt")
        jobs.append({
            "title": j["text"], "url": j.get("hostedUrl", ""),
            "location": (j.get("categories") or {}).get("location") or "",
            "posted": datetime.fromtimestamp(created / 1000, tz=timezone.utc).date().isoformat() if created else None,
            "remote": j.get("workplaceType") == "remote", "country": j.get("country"),
            "description": "\n".join([j.get("descriptionPlain") or "", lists, j.get("additionalPlain") or "", j.get("salaryDescriptionPlain") or ""]),
        })
    return True, jobs


def ashby(token: str, wanted, known):
    data = _get(f"https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=true")
    if not data:
        return False, []
    jobs = []
    for j in data.get("jobs") or []:
        if not wanted(j.get("title") or ""):
            continue
        address = (j.get("address") or {}).get("postalAddress") or {}
        place = j.get("location") or ""
        region = address.get("addressRegion")
        if region and region.lower() not in place.lower():
            place = _place(place, region)
        jobs.append({
            "title": j["title"], "url": j.get("jobUrl", ""), "location": place, "posted": (j.get("publishedAt") or "")[:10] or None,
            "remote": bool(j.get("isRemote")), "country": address.get("addressCountry"),
            "description": "\n".join([j.get("descriptionPlain") or "", (j.get("compensation") or {}).get("compensationTierSummary") or ""]),
        })
    return True, jobs


def smartrecruiters(token: str, wanted, known):
    jobs, offset = [], 0
    while True:
        data = _get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100&offset={offset}")
        if not data:
            return False, []
        for j in data.get("content") or []:
            if not wanted(j.get("name") or ""):
                continue
            url = f"https://jobs.smartrecruiters.com/{token}/{j['id']}"
            loc = j.get("location") or {}
            text = ""
            if url not in known:
                sections = ((_get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings/{j['id']}") or {}).get("jobAd") or {}).get("sections") or {}
                text = "\n".join((sections.get(k) or {}).get("text") or "" for k in ("jobDescription", "qualifications", "additionalInformation"))
            jobs.append({"title": j["name"], "url": url, "location": _place(loc.get("city"), loc.get("region")),
                         "posted": (j.get("releasedDate") or "")[:10] or None, "remote": bool(loc.get("remote")),
                         "country": loc.get("country"), "description": text})
        offset += 100
        if offset >= data.get("totalFound", 0):
            return True, jobs


def breezyhr(token: str, wanted, known):
    data = _get(f"https://{token}.breezy.hr/json")
    if not isinstance(data, list):
        return False, []
    jobs = []
    for j in data:
        if not wanted(j.get("name") or ""):
            continue
        loc = j.get("location") or {}
        url = j.get("url") or f"https://{token}.breezy.hr/p/{j.get('friendly_id', '')}"
        page = "" if url in known else (_get(url, as_json=False) or "")
        jobs.append({"title": j["name"], "url": url, "location": loc.get("name") or _place(loc.get("city"), (loc.get("state") or {}).get("id")),
                     "posted": (j.get("published_date") or "")[:10] or None, "remote": bool(loc.get("is_remote")),
                     "country": (loc.get("country") or {}).get("id"), "description": f"{j.get('salary') or ''}\n{_body(page)}"})
    return True, jobs


def bamboohr(token: str, wanted, known):
    data = _get(f"https://{token}.bamboohr.com/careers/list")
    if not data or "result" not in data:
        return False, []
    jobs = []
    for j in data["result"] or []:
        if not wanted(j.get("jobOpeningName") or ""):
            continue
        url = f"https://{token}.bamboohr.com/careers/{j['id']}"
        loc = j.get("location") or {}
        detail = {} if url in known else (((_get(f"{url}/detail") or {}).get("result") or {}).get("jobOpening") or {})
        jobs.append({"title": j["jobOpeningName"], "url": url, "location": _place(loc.get("city"), loc.get("state")),
                     "posted": (detail.get("datePosted") or "")[:10] or None, "remote": bool(j.get("isRemote")), "country": None,
                     "description": f"{detail.get('compensation') or ''}\n{detail.get('description') or ''}"})
    return True, jobs


def _body(page: str) -> str:
    """The posting's text without scripts, styles and navigation."""
    import re
    page = re.sub(r"<(script|style|nav|header|footer)\b.*?</\1>", " ", page, flags=re.I | re.S)
    start = page.find('class="description"')
    return page[max(0, start):] if start >= 0 else page


FEEDS = {"lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters, "breezyhr": breezyhr, "bamboohr": bamboohr}
