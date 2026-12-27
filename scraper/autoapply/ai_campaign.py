"""AI-company campaign: find, choose and queue a small number of good applications.

Runs on the user's own computer. It reads the companies' public job boards, picks
entry-level engineering roles, respects per-company limits, prepares the answers
and queues them for the browser extension, which fills them in the user's Chrome.
Only the user presses Submit.

    python -m autoapply.ai_campaign preview            # show picks, change nothing
    python -m autoapply.ai_campaign check              # is the saved profile safe to send?
    python -m autoapply.ai_campaign park-old           # hold everything queued before this
    python -m autoapply.ai_campaign run                # prepare picks for review
    python -m autoapply.ai_campaign run --submit       # open complete ones in Chrome; you check and press Submit
    python -m autoapply.ai_campaign run --submit --loop

It never solves CAPTCHAs; the extension stops and asks when one appears.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import html
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRAPER = HERE.parent
ROOT = SCRAPER.parent
for p in (HERE, SCRAPER):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

TARGETS_FILE = ROOT / "shared" / "ai-campaign-targets.json"
CAMPAIGN = "ai-startups"
DAILY_LIMIT = 15
MAX_YEARS = 2
LIVE = ("pending", "processing", "submit_requested", "submitting", "waiting_for_browser",
        "browser_filling", "waiting_for_user", "prepared")
CLAIMABLE = ("submit_requested", "waiting_for_browser", "browser_filling", "waiting_for_user")

# ---------------------------------------------------------------- choosing jobs

_WANT = re.compile(
    r"software (?:development )?engineer|software developer|\bswe\b|\bsde\b|full[\s-]?stack|back[\s-]?end|front[\s-]?end"
    r"|product engineer|founding engineer|platform engineer|infrastructure engineer|data engineer"
    r"|forward[\s-]deployed|member of (?:the )?technical staff|\bmts\b"
    r"|\b(?:ai|ml|llm|agents?|machine learning|applied ai) engineer|engineer.{0,20}\b(?:ai|agents?)\b"
    r"|new grad.{0,30}engineer|engineer.{0,30}new grad", re.I)
_TOO_SENIOR = re.compile(
    r"\bsenior\b|\bsr\b|\bstaff\b|\bprincipal\b|\blead\b|\bleader\b|\bmanager\b|\bmgr\b|\bhead\b|\bdirector\b"
    r"|\bvp\b|\barchitect\b|\bdistinguished\b|\bfellow\b|\bii\b|\biii\b|\biv\b|\bl[4-9]\b|\bmid[\s-]?level\b"
    r"|\bexperienced\b|\bphd\b", re.I)
_OTHER_JOB = re.compile(
    r"\bsales\b|\brecruit|\bmarketing\b|\bsupport\b|\bsolutions?\b|\bcustomer\b|\bhardware\b|\bfirmware\b"
    r"|\bmechanical\b|\belectrical\b|\bfield\b|\bsecurity\b|\bintern(?:ship)?\b|\bco-?op\b|\bcontract(?:or)?\b"
    r"|\bpart[\s-]time\b|\bit\b|\bclient platform\b|\bcreative\b|\bios\b|\bandroid\b|\bembedded\b|\bcuda\b|\bkernels?\b|\bcompiler\b|\bfinance\b|\btax\b"
    r"|\bclearance\b|\bgovernment\b|\bnetwork engineer|\bdata cent(?:er|re)\b|\bresearch scientist\b", re.I)
_NEW_GRAD = re.compile(r"new grad|early[\s-]career|university grad|entry[\s-]level|\bjunior\b|recent grad|\bengineer i\b", re.I)
_GRAD_LATER = re.compile(r"(?:graduat|degree|class of)[^.]{0,80}\b20(?:2[7-9]|3\d)\b", re.I)
_GRAD_2026 = re.compile(r"(?:graduat|degree|class of)[^.]{0,80}\b2026\b", re.I)
_YEARS = re.compile(
    r"(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|—|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b(?!\s*(?:old|ago|of age))", re.I)
_EXPERIENCE = re.compile(r"experience|building|writing|shipping|engineering|professional|industry|developing|working", re.I)


def title_ok(title: str) -> bool:
    # "Member of Technical Staff" is a normal engineer title at AI labs.
    t = re.sub(r"member of (?:the )?technical staff", "mts", title, flags=re.I)
    return bool(_WANT.search(t)) and not _TOO_SENIOR.search(t) and not _OTHER_JOB.search(t)


def required_years(text: str) -> int:
    """Highest experience minimum the posting states; 0 when it states none."""
    top = 0
    for m in _YEARS.finditer(text or ""):
        n = int(m.group(1))
        around = text[max(0, m.start() - 60): m.end() + 70]
        if n <= 15 and _EXPERIENCE.search(around):
            top = max(top, n)
    return top


def wrong_class(title: str, text: str) -> bool:
    """The role is for people graduating in 2027 or later (this resume says May 2026)."""
    if _GRAD_2026.search(text or ""):
        return False
    return bool(_GRAD_LATER.search(text or "") or re.search(r"\b202[7-9]\b", title))


def score(title: str) -> int:
    s = 0
    if _NEW_GRAD.search(title):
        s += 10
    if re.search(r"\bai\b|agent|llm|applied", title, re.I):
        s += 3
    if re.search(r"full[\s-]?stack|back[\s-]?end|platform|infrastructure|data engineer|product engineer", title, re.I):
        s += 2
    if re.search(r"software engineer|founding", title, re.I):
        s += 1
    if re.search(r"research|machine learning|\bml\b", title, re.I):
        s -= 2
    return s


def _plain(raw: str) -> str:
    text = html.unescape(html.unescape(raw or ""))
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()


def parse_board(target: dict, data) -> list[dict]:
    """Turn a public board response into plain job dicts."""
    out = []
    ats = target["ats"]
    rows = data if ats == "lever" else (data or {}).get("jobs") or []
    for r in rows:
        if ats == "greenhouse":
            only = target.get("only")  # one team on a parent company's shared board
            if only and not re.search(only, json.dumps([r.get("title"), r.get("departments"), r.get("offices"),
                                                        r.get("metadata")]), re.I):
                continue
            token = target["token"]
            job = {"title": r.get("title"), "location": (r.get("location") or {}).get("name"),
                   "url": f"https://job-boards.greenhouse.io/{token}/jobs/{r.get('id')}",
                   "source_url": r.get("absolute_url"), "text": _plain(r.get("content"))}
        elif ats == "ashby":
            if r.get("isListed") is False:
                continue
            places = [r.get("location")] + [x.get("location") for x in r.get("secondaryLocations") or []]
            job = {"title": r.get("title"), "location": " | ".join(x for x in places if x),
                   "url": r.get("jobUrl"), "text": r.get("descriptionPlain") or _plain(r.get("descriptionHtml"))}
        else:
            lists = " ".join(f"{x.get('text', '')} {_plain(x.get('content'))}" for x in r.get("lists") or [])
            job = {"title": r.get("text"), "location": (r.get("categories") or {}).get("location"),
                   "url": r.get("hostedUrl"), "text": f"{r.get('descriptionPlain') or ''} {lists}"}
        if job["title"] and job["url"]:
            job["title"] = job["title"].strip()
            out.append(job)
    return out


def fetch_board(target: dict) -> list[dict]:
    import requests
    url = {
        "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
        "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
        "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    }[target["ats"]].format(target["token"])
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return parse_board(target, r.json())


_BAY = re.compile(
    r"san francisco|\bsf\b|bay area|south san|santa clara|palo alto|mountain view|sunnyvale|menlo park|san jose"
    r"|redwood city|san mateo|cupertino|oakland|berkeley|burlingame|foster city|fremont|milpitas|san carlos|emeryville"
    r"|silicon valley|los altos|los gatos|campbell, ca|belmont, ca|san bruno|pleasanton", re.I)
_NYC = re.compile(r"new york|\bnyc?\b|manhattan|brooklyn", re.I)
_REMOTE = re.compile(r"\bremote\b", re.I)


def location_ok(location: str | None, priority: int) -> bool:
    """Bay Area for everyone; New York or US-remote only at the main companies."""
    from db import is_us_location
    loc = location or ""
    if _BAY.search(loc):
        return True
    return priority <= 2 and bool(_NYC.search(loc) or (_REMOTE.search(loc) and is_us_location(loc)))


def eligible(jobs: list[dict], priority: int = 1) -> list[dict]:
    best = {}
    # Bay Area postings first, so the same role in two offices keeps the local one.
    for j in sorted(jobs, key=lambda j: not _BAY.search(j.get("location") or "")):
        if not title_ok(j["title"]) or not location_ok(j.get("location"), priority):
            continue
        if wrong_class(j["title"], j.get("text", "")):
            continue
        years = required_years(j.get("text", ""))
        if years > MAX_YEARS:
            continue
        key = re.sub(r"\W+", " ", j["title"].lower()).strip()  # same role in several offices = one application
        best.setdefault(key, {**j, "years": years, "score": score(j["title"]) + (4 if _BAY.search(j.get("location") or "") else 0)})
    return sorted(best.values(), key=lambda j: -j["score"])


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def choose(boards: list[tuple[dict, list[dict]]], used: dict[str, int], seen_urls: set[str],
           limit: int, defaults: dict) -> list[tuple[dict, dict]]:
    """Take turns between companies, best role first, never above a company's cap."""
    lanes = []
    for target, jobs in sorted(boards, key=lambda b: b[0]["priority"]):
        room = target.get("cap", defaults["cap"]) - used.get(norm(target["name"]), 0)
        fresh = [j for j in jobs if j["url"] not in seen_urls]
        if room > 0 and fresh:
            lanes.append((target, fresh[:room]))
    picks, turn = [], 0
    while len(picks) < limit and any(len(jobs) > turn for _, jobs in lanes):
        for target, jobs in lanes:
            if len(jobs) > turn and len(picks) < limit:
                picks.append((target, jobs[turn]))
        turn += 1
    return picks


# ------------------------------------------------------------ profile safety

_QA_MARKERS = ("northstar cloud", "campus event planner")
_PERSONAL = re.compile(r"personally completed|arbitrat", re.I)


def profile_problems(row: dict) -> tuple[list[str], list[str]]:
    """(blockers, warnings). The resume is the source of truth."""
    bad, warn = [], []
    resume = re.sub(r"\s+", " ", row.get("resume_text") or "").lower()
    custom = row.get("custom_answers") or {}
    if not row.get("resume_url") or not resume:
        bad.append("No resume with readable text is saved.")
    everything = json.dumps({k: v for k, v in row.items() if k != "resume_text"}, default=str).lower()
    for marker in _QA_MARKERS:
        if marker in everything:
            bad.append(f'Test data "{marker}" is still in your saved answers.')
    company = (row.get("current_company") or "").strip()
    if company and resume and company.lower() not in resume:
        bad.append(f'Current company "{company}" is not on your resume.')
    grad = str(row.get("education_graduation_date") or "")
    if grad and resume and grad.lower() not in resume:
        bad.append(f'Graduation date "{grad}" is not on your resume.')
    for q, a in custom.items():
        if "graduat" in q.lower() and str(a).lower() not in resume:
            bad.append(f'Saved answer for "{q[:60]}" is "{a}", which is not on your resume.')
    if any("personally completed" in str(q).lower() for q in custom):
        bad.append('A saved answer certifies you "personally completed" the application. Automation cannot say that for you.')
    gpa = str(row.get("education_gpa") or "")
    digits = lambda s: re.sub(r"\D", "", str(s or ""))[-10:]
    if resume and digits(row.get("phone")) and digits(row.get("phone")) not in digits_all(resume):
        bad.append("The saved phone number is not the one on your resume.")
    if resume and (row.get("email") or "").lower() not in resume:
        bad.append(f'The saved email "{row.get("email")}" is not the one on your resume.')
    link = (row.get("linkedin_url") or "").lower().rstrip("/").split("/in/")
    if resume and row.get("linkedin_url") and (len(link) != 2 or f"linkedin.com/in/{link[1]}" not in resume):
        bad.append("The saved LinkedIn link is not the one on your resume.")
    if gpa and gpa not in resume and custom.get("__fact:gpa_confirmed") != "Yes":
        warn.append(f"GPA {gpa} is not on your resume. Confirm it or clear it.")
    if str(custom.get("__fact:production_ai_agent_experience", "")).lower() == "yes":
        warn.append('You answer "Yes" to production AI agent experience. Confirm that is true.')
    return bad, warn


def digits_all(text: str) -> str:
    return re.sub(r"\D", "", text)


def same_resume(saved: str, attached: str) -> bool:
    """Is the PDF that gets attached the resume the answers were based on?"""
    words = lambda t: set(re.findall(r"[a-z]{4,}", (t or "").lower()))
    a, b = words(saved), words(attached)
    return bool(a and b) and len(a & b) / len(a | b) >= 0.9


def needs_a_person(fields: list[dict]) -> bool:
    return any(_PERSONAL.search(str(f.get("label") or "")) for f in fields or [])


# ---------------------------------------------------------------- database work

def connect():
    from prepare_worker import _load_env
    _load_env()
    url = os.environ.get("SUPABASE_URL") or os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        raise SystemExit("Add the Supabase URL and service key to .env.local first.")
    os.environ.setdefault("SUPABASE_URL", url)
    os.environ.setdefault("SUPABASE_SERVICE_KEY", key)
    from supabase import create_client
    return create_client(url, key)


def find_user(client, wanted: str | None) -> str:
    if wanted:
        return wanted
    rows = (client.table("user_profiles").select("user_id")
            .eq("auto_apply_enabled", True).eq("auto_apply_rules_enabled", True).execute().data) or []
    if len(rows) != 1:
        raise SystemExit("More than one profile matches. Pass --user <id>.")
    return rows[0]["user_id"]


def page(query):
    rows, start = [], 0
    while True:
        chunk = query().order("id").range(start, start + 999).execute().data or []
        rows += chunk
        if len(chunk) < 1000:
            return rows
        start += 1000


def history(client, user: str, targets: list[dict], defaults: dict, now=None):
    """Applications already counted against each cap, and postings already used."""
    now = now or dt.datetime.now(dt.timezone.utc)
    queue = page(lambda: client.table("autoapply_job_queue")
                 .select("id,company_name,job_url,status,submitted_at,created_at,answers").eq("user_id", user))
    return count_history(queue, targets, defaults, now)


def count_history(queue: list[dict], targets: list[dict], defaults: dict, now):
    windows = {norm(t["name"]): t.get("window_days", defaults["window_days"]) for t in targets}
    when = lambda s: dt.datetime.fromisoformat(re.sub(r"\.\d+", "", s).replace("Z", "+00:00"))
    used, seen, today = {}, set(), 0
    for r in queue:
        ours = (r.get("answers") or {}).get("campaign") == CAMPAIGN
        sent = r.get("submitted_at")
        if ours and not sent and r["status"] == "processing":
            continue  # a run that was closed halfway; pick it up again
        if sent or ours:
            seen.add(r.get("job_url"))
        if ours and now - when(r["created_at"]) < dt.timedelta(days=1):
            today += 1
        key = norm(r.get("company_name"))
        recent = sent and now - when(sent) < dt.timedelta(days=windows.get(key, defaults["window_days"]))
        # Early test runs do not use up a company's limit, but their postings stay in `seen`.
        if sent and sent[:10] < defaults.get("ignore_sent_before", ""):
            recent = False
        if recent or (ours and not sent and r["status"] in LIVE):
            used[key] = used.get(key, 0) + 1
    return used, seen, today


def old_claimable(client, user: str) -> list[dict]:
    rows = page(lambda: client.table("autoapply_job_queue").select("id,status,answers")
                .eq("user_id", user).in_("status", list(CLAIMABLE)))
    return [r for r in rows if (r.get("answers") or {}).get("campaign") != CAMPAIGN]


def park_old(client, user: str) -> None:
    rows = old_claimable(client, user)
    if not rows:
        print("Nothing old is waiting.")
        return
    backup = ROOT / ".qa" / f"parked-{dt.datetime.now():%Y%m%d-%H%M%S}.json"
    backup.parent.mkdir(exist_ok=True)
    backup.write_text(json.dumps([{"id": r["id"], "status": r["status"]} for r in rows]), encoding="utf-8")
    ids = [r["id"] for r in rows]
    for i in range(0, len(ids), 100):
        client.table("autoapply_job_queue").update({"status": "skipped"}).in_("id", ids[i:i + 100]).execute()
    print(f"Held {len(ids)} old applications. Their previous status is saved in {backup}")


def for_later_grads(fields: list[dict]) -> bool:
    """A required question that only later graduates can truthfully answer yes to."""
    return any(f.get("required") and re.search(r"confirm.*graduat", str(f.get("label") or ""), re.I)
               and re.search(r"(?:fall|winter|december) 2026|2027", str(f.get("label") or ""), re.I)
               and not re.search(r"(?:spring|may|summer) 2026", str(f.get("label") or ""), re.I)
               for f in fields or [])


def own_words(fields: list[dict]) -> list[dict]:
    """Clear AI drafts at companies that want the applicant's own first draft."""
    return [{**f, "value": None, "source": "user_needed"} if f.get("source") == "ai_drafted" else f
            for f in fields or []]


def queue_and_prepare(client, user: str, picks, submit: bool, open_all: bool = False) -> None:
    from prepare_worker import _prepare_with_retries, build_profile
    from radar import generate_job_id
    profile = build_profile(client, user)
    profile.auto_submit = False  # each job below decides for itself
    companies = {t["slug"]: {"ats_token": t["token"]} for t, _ in picks}
    for n, (target, job) in enumerate(picks, 1):
        try:
            _one_pick(client, user, companies, profile, n, len(picks), target, job, submit, open_all,
                      _prepare_with_retries, generate_job_id)
        except Exception as e:  # one bad posting never stops the rest
            print(f"      skipped: {type(e).__name__}: {str(e)[:120]}", flush=True)


def _one_pick(client, user, companies, profile, n, total, target, job, submit, open_all,
              _prepare_with_retries, generate_job_id) -> None:
    print(f"  [{n}/{total}] {target['name']}: {job['title']} ... (usually under a minute)", flush=True)
    auto = submit and target.get("mode") != "review"
    existing = (client.table("jobs").select("id").eq("url", job["url"]).limit(1).execute().data) or []
    job_id = existing[0]["id"] if existing else generate_job_id(target["slug"], job["title"], job["url"])
    client.table("jobs").upsert({
        "id": job_id, "company_slug": target["slug"], "company_name": target["name"],
        "title": job["title"], "location": job.get("location") or "", "url": job["url"],
        "tier": "ai", "source": target["ats"], "ats_type": target["ats"], "is_active": True,
    }, on_conflict="id").execute()
    # 'legacy' is never claimed by the extension, so review items stay put.
    fields = {"user_id": user, "job_id": job_id, "job_title": job["title"],
              "company_slug": target["slug"], "company_name": target["name"], "job_url": job["url"],
              "ats_type": target["ats"], "priority": 1, "status": "processing",
              "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),  # newest first in the inbox
              "prepared_data": None, "needs_user": None, "ready_pct": None, "prepare_log": None,
              "authorization_source": "standing_rule" if auto else "legacy",
              "answers": {"campaign": CAMPAIGN, "submit_after_prepare": auto}}
    mine = (client.table("autoapply_job_queue").select("id,status").eq("user_id", user)
            .eq("job_id", job_id).limit(1).execute().data) or []
    if mine:
        if mine[0]["status"] in ("submitted", "applied"):
            return
        row = client.table("autoapply_job_queue").update(fields).eq("id", mine[0]["id"]).execute().data[0]
    else:
        row = client.table("autoapply_job_queue").insert(fields).execute().data[0]
    _prepare_with_retries(client, companies, row, copy.deepcopy(profile))
    done = (client.table("autoapply_job_queue").select("status,prepared_data")
            .eq("id", row["id"]).single().execute().data) or {}
    status = done.get("status")
    ready = done.get("prepared_data")
    if status in ("prepared", "submit_requested") and for_later_grads(ready):
        client.table("autoapply_job_queue").update(
            {"status": "skipped", "authorization_source": "legacy"}).eq("id", row["id"]).execute()
        print("      skipped: only for later graduates", flush=True)
        return
    if target.get("mode") == "review" and ready:
        ready = own_words(ready)
        client.table("autoapply_job_queue").update({"prepared_data": ready, "needs_user": [
            f for f in ready if f.get("required") and f.get("source") == "user_needed"]}).eq("id", row["id"]).execute()
    if open_all and target.get("mode") != "review" and status in ("prepared", "submit_requested"):
        # Everything opens and fills in the browser, complete or not. The user
        # finishes what is blank and is the only one who presses Submit.
        client.table("autoapply_job_queue").update(
            {"status": "waiting_for_browser", "authorization_source": "standing_rule", "priority": 7}
        ).eq("id", row["id"]).execute()
        status = "ready, your browser will fill it in"
    elif auto and status == "submit_requested" and needs_a_person(done.get("prepared_data")):
        client.table("autoapply_job_queue").update(
            {"status": "prepared", "authorization_source": "legacy"}).eq("id", row["id"]).execute()
        status = "prepared (you must certify this one yourself)"
    label = {"submit_requested": "ready, Chrome will open it for you to check", "prepared": "waiting for your review"}
    print(f"      {label.get(status, status)}", flush=True)


# ------------------------------------------------------------------------ CLI

def load_targets() -> dict:
    return json.loads(TARGETS_FILE.read_text(encoding="utf-8"))


def scan(config: dict) -> list[tuple[dict, list[dict]]]:
    print(f"Checking {len(config['targets'])} companies for open roles (1-2 minutes)...", flush=True)
    from concurrent.futures import ThreadPoolExecutor

    def read(t):
        for wait in (0, 5):  # one retry: a busy board is not a closed one
            time.sleep(wait)
            try:
                return t, eligible(fetch_board(t), t["priority"]), None
            except Exception as e:
                error = e
        return t, [], error

    boards = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for t, jobs, error in pool.map(read, config["targets"]):
            if error:
                code = getattr(getattr(error, "response", None), "status_code", "")
                print(f"  could not read {t['name']}: {type(error).__name__} {code}")
            else:
                boards.append((t, jobs))
    return boards


def one_round(args, config) -> None:
    client = connect()
    user = find_user(client, args.user)
    row = client.table("user_profiles").select("*").eq("user_id", user).single().execute().data
    bad, warn = profile_problems(row)
    if row.get("resume_url"):
        from resume_text import extract_resume_text
        if not same_resume(row.get("resume_text"), extract_resume_text(row["resume_url"])):
            bad.append("The resume PDF in the app is not your current one. Upload it under Settings > Profile.")
    for w in warn:
        print("CHECK:", w)
    for b in bad:
        print("FIX:", b)
    if args.command == "check":
        print("Not safe to send yet." if bad else "Profile matches your resume.")
        return
    if args.command == "park-old":
        park_old(client, user)
        return
    if args.command == "run":
        if bad:
            raise SystemExit("Stopped: fix the profile first, so no wrong facts go out.")
        waiting = old_claimable(client, user)
        if (args.submit or args.open) and waiting:
            raise SystemExit(f"Stopped: {len(waiting)} old applications would also open. Run park-old first.")
    used, seen, today = history(client, user, config["targets"], config["defaults"])
    limit = max(0, args.limit - today)
    picks = choose(scan(config), used, seen, limit, config["defaults"])
    print(f"\n{len(picks)} picks ({today} already queued in the last 24 hours):")
    for t, j in picks:
        tag = " [review only]" if t.get("mode") == "review" else ""
        print(f"  {t['name']}: {j['title']} ({j.get('location') or 'location not listed'}){tag}\n      {j['url']}")
    print("\nApply to these yourself:")
    for h in config["by_hand"]:
        print(f"  {h['name']}: {h['note']} {h['url']}")
    if args.command == "run" and picks:
        print()
        queue_and_prepare(client, user, picks, args.submit, args.open)


def main() -> None:
    ap = argparse.ArgumentParser(description="AI-company application campaign")
    ap.add_argument("command", choices=["preview", "check", "park-old", "run"])
    ap.add_argument("--user")
    ap.add_argument("--limit", type=int, default=DAILY_LIMIT, help="most applications per 24 hours")
    ap.add_argument("--submit", action="store_true", help="open complete applications in Chrome for you to check and submit")
    ap.add_argument("--open", action="store_true", help="fill every prepared form in the browser and leave it open for you")
    ap.add_argument("--loop", action="store_true", help="repeat every 3 hours")
    args = ap.parse_args()
    import logging
    for noisy in ("httpx", "httpcore", "prepare_worker"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    config = load_targets()
    while True:
        try:
            one_round(args, config)
        except SystemExit:
            raise
        except Exception as e:
            if not args.loop:
                raise
            print(f"This round failed ({type(e).__name__}: {e}). Trying again later.")
        if not (args.loop and args.command == "run"):
            return
        print("\nNext check in 3 hours. Leave this window open.")
        time.sleep(3 * 3600)


if __name__ == "__main__":
    main()
