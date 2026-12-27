import datetime as dt
import unittest
from unittest import mock

import autoapply.ai_campaign as c

NOW = dt.datetime(2026, 12, 27, tzinfo=dt.timezone.utc)
D = {"cap": 3, "window_days": 90}


def target(name, **kw):
    return {"slug": name.lower(), "name": name, "ats": "ashby", "token": name, "priority": 2, **kw}


def job(n, title="Software Engineer"):
    return {"title": title, "url": f"https://x/{n}", "score": 1}


class Choosing(unittest.TestCase):
    def test_titles(self):
        for t in ("Software Engineer", "Software Engineer, New Grad", "Member of Technical Staff", "Founding Engineer",
                  "Forward Deployed Engineer", "Applied AI Engineer", "Software Engineer - Applied AI ",
                  "Full Stack Engineer, Growth"):
            self.assertTrue(c.title_ok(t), t)
        for t in ("Senior Software Engineer", "Staff Software Engineer", "Software Engineer II", "Sales Engineer",
                  "Software Engineer Intern", "Technical Recruiter, Software", "Engineering Manager, Backend",
                  "Software Engineer - Kernels/CUDA (C++)", "Senior Member of Technical Staff", "Hardware Engineer",
                  "IT Systems Engineer, Client Platform Engineer, ChromeOS", "Creative AI Engineer", "Research Engineer"):
            self.assertFalse(c.title_ok(t), t)

    def test_years(self):
        self.assertEqual(c.required_years("You have 5+ years of experience building APIs"), 5)
        self.assertEqual(c.required_years("1-3 years of professional experience"), 1)
        self.assertEqual(c.required_years("0 to 2 years experience"), 0)
        self.assertEqual(c.required_years("Founded 10 years ago. Vesting over 4 years."), 0)

    def test_same_role_in_two_offices_counts_once(self):
        rows = [{"title": "Software Engineer", "location": "San Francisco, CA", "url": "a", "text": ""},
                {"title": "Software Engineer", "location": "New York, NY", "url": "b", "text": ""},
                {"title": "Backend Engineer", "location": "London, UK", "url": "c", "text": ""}]
        self.assertEqual([j["url"] for j in c.eligible(rows)], ["a"])

    def test_graduation_year(self):
        self.assertTrue(c.wrong_class("Software Engineer, New Grad 2027", ""))
        self.assertTrue(c.wrong_class("Software Engineer", "Expected graduation in Spring 2027"))
        self.assertFalse(c.wrong_class("Software Engineer, New Grad 2027", "You graduated between May 2026 and June 2027"))
        self.assertFalse(c.wrong_class("Software Engineer - New Grad", "Recent graduates welcome. Our 2027 roadmap is big."))

    def test_locations(self):
        for loc in ("San Francisco", "SF Office", "Palo Alto, CA", "London | San Francisco"):
            self.assertTrue(c.location_ok(loc, 3), loc)
        for loc in ("New York City", "Remote - US", "Remote"):
            self.assertTrue(c.location_ok(loc, 2), loc)
            self.assertFalse(c.location_ok(loc, 3), loc)
        for loc in ("Seattle, WA", "London", "Remote - Germany", "Toronto", "", None):
            self.assertFalse(c.location_ok(loc, 1), loc)

    def test_caps_turns_and_seen(self):
        boards = [(target("OpenAI", cap=5, priority=1), [job(i) for i in range(20)]),
                  (target("Mercor"), [job(100 + i) for i in range(9)]),
                  (target("Full"), [job(200)])]
        picks = c.choose(boards, {"openai": 3, "full": 3}, {"https://x/0"}, 50, D)
        names = [t["name"] for t, _ in picks]
        self.assertEqual((names.count("OpenAI"), names.count("Mercor"), names.count("Full")), (2, 3, 0))
        self.assertNotIn("https://x/0", [j["url"] for _, j in picks])
        self.assertEqual(names[:2], ["OpenAI", "Mercor"])
        self.assertEqual(len(c.choose(boards, {}, set(), 4, D)), 4)

    def test_history_windows(self):
        def r(name, sent=None, status="submitted", ours=False, made="2026-12-26T12:00:00+00:00"):
            return {"company_name": name, "job_url": name + str(sent), "status": status, "submitted_at": sent,
                    "created_at": made, "answers": {"campaign": c.CAMPAIGN} if ours else None}
        used, seen, today = c.count_history([
            r("OpenAI", "2026-08-01T00:00:00.12+00:00"), r("xAI", "2026-08-01T00:00:00+00:00"),
            r("xAI", "2026-12-01T00:00:00+00:00"), r("Mercor", status="submit_requested", ours=True),
            r("Mercor", status="waiting_for_browser"), r("Harvey", status="processing", ours=True)], [target("OpenAI", window_days=180)], D, NOW)
        self.assertEqual(used, {"openai": 1, "xai": 1, "mercor": 1})
        self.assertEqual(today, 1)
        self.assertEqual(len(seen), 4)


    def test_old_test_runs_do_not_use_up_the_limit(self):
        row = {"company_name": "xAI", "job_url": "u", "status": "submitted", "answers": None,
               "submitted_at": "2026-10-04T07:06:49+00:00", "created_at": "2026-10-04T07:00:00+00:00"}
        used, seen, _ = c.count_history([row], [], {**D, "ignore_sent_before": "2026-10-05"}, NOW)
        self.assertEqual((used, seen), ({}, {"u"}))

class Boards(unittest.TestCase):
    def test_shared_board_keeps_only_that_team(self):
        rows = {"jobs": [{"id": 1, "title": "Software Engineer", "departments": [{"name": "SpaceXSI"}]},
                         {"id": 2, "title": "Software Engineer", "departments": [{"name": "Starlink"}]}]}
        got = c.parse_board({"ats": "greenhouse", "token": "spacex", "only": "spacexsi"}, rows)
        self.assertEqual([j["url"][-1] for j in got], ["1"])

    def test_ashby_name_box_gets_the_full_name(self):
        from field_knowledge_base import lookup_field
        self.assertEqual(lookup_field("Legal Name", "_systemfield_name")[0], "full_name")

    def test_parse(self):
        g = c.parse_board({"ats": "greenhouse", "token": "xai"}, {"jobs": [
            {"id": 7, "title": " SWE ", "location": {"name": "SF"}, "content": "&lt;p&gt;3+ years of experience&lt;/p&gt;"}]})
        self.assertEqual((g[0]["title"], g[0]["url"]), ("SWE", "https://job-boards.greenhouse.io/xai/jobs/7"))
        self.assertEqual(c.required_years(g[0]["text"]), 3)
        a = c.parse_board({"ats": "ashby"}, {"jobs": [
            {"title": "A", "jobUrl": "u", "location": "SF", "secondaryLocations": [{"location": "NYC"}], "isListed": True},
            {"title": "Hidden", "jobUrl": "v", "isListed": False}]})
        self.assertEqual([(j["title"], j["location"]) for j in a], [("A", "SF | NYC")])


class Profile(unittest.TestCase):
    good = {"resume_url": "u", "phone": "540-282-0000", "email": "a@emu.edu", "linkedin_url": "https://linkedin.com/in/abe",
            "resume_text": "540-282-0000 a@emu.edu linkedin.com/in/abe Aug. 2022 - May 2026 Software Engineer Palo Alto  Networks",
            "current_company": "Palo Alto Networks", "education_graduation_date": "May 2026", "custom_answers": {}}

    def test_good(self):
        self.assertEqual(c.profile_problems(self.good), ([], []))

    def test_test_data_blocks(self):
        bad, warn = c.profile_problems({**self.good, "current_company": "Northstar Cloud", "education_gpa": "3.6",
            "education_graduation_date": "May 2028", "proud_project": "A campus event planner",
            "custom_answers": {"expected graduation": "May 2028", "I have personally completed this": "Yes"}})
        self.assertEqual((len(bad), len(warn)), (6, 1))
        bad, _ = c.profile_problems({**self.good, "phone": "14087534000", "email": "x@y.z", "linkedin_url": "https:linkdein/johndowe"})
        self.assertEqual(len(bad), 3)

    def test_confirmed_gpa_and_resume_match(self):
        row = {**self.good, "education_gpa": "3.6", "custom_answers": {"__fact:gpa_confirmed": "Yes"}}
        self.assertEqual(c.profile_problems(row), ([], []))
        self.assertTrue(c.same_resume("alpha bravo charlie", "Charlie  Bravo\nalpha"))
        self.assertFalse(c.same_resume("alpha bravo charlie", "alpha delta"))
        self.assertFalse(c.same_resume("alpha", ""))


class FakeQuery:
    def __init__(self, db, table):
        self.db, self.t, self.f, self.op = db, table, [], None
    def select(self, *_): return self
    def order(self, *_): return self
    def range(self, a, b): self.r = (a, b); return self
    def limit(self, *_): return self
    def single(self): self.one = True; return self
    def eq(self, k, v): self.f.append(lambda r: r.get(k) == v); return self
    def in_(self, k, v): self.f.append(lambda r: r.get(k) in v); return self
    def insert(self, d): self.op = ("i", d); return self
    def upsert(self, d, **_): self.op = ("i", d); return self
    def update(self, d): self.op = ("u", d); return self
    def execute(self):
        rows = self.db.setdefault(self.t, [])
        if self.op and self.op[0] == "i":
            row = {"id": f"q{len(rows)}", **self.op[1]}; rows.append(row); hit = [row]
        else:
            hit = [r for r in rows if all(f(r) for f in self.f)]
            if self.op:
                for r in hit: r.update(self.op[1])
            a, b = getattr(self, "r", (0, 10 ** 6)); hit = hit[a:b + 1]
        return mock.Mock(data=(hit[0] if hit else None) if getattr(self, "one", False) else [dict(r) for r in hit])


class Queueing(unittest.TestCase):
    def setUp(self):
        self.db = {}
        self.client = mock.Mock(table=lambda t: FakeQuery(self.db, t))

    def run_queue(self, picks, submit, label="Name"):
        def prepare(client, _c, row, _p):
            ok = row["answers"]["submit_after_prepare"]
            client.table("autoapply_job_queue").update({"status": "submit_requested" if ok else "prepared",
                "prepared_data": [{"label": label, "required": True}]}).eq("id", row["id"]).execute()
        worker = mock.Mock(_prepare_with_retries=prepare, build_profile=lambda *_: mock.MagicMock())
        radar = mock.Mock(generate_job_id=lambda s, t, u: u)
        with mock.patch.dict("sys.modules", {"prepare_worker": worker, "radar": radar}), \
                mock.patch.object(c.copy, "deepcopy", lambda x: x), mock.patch("builtins.print"):
            c.queue_and_prepare(self.client, "me", picks, submit)
        return {r["company_name"]: (r["status"], r["authorization_source"]) for r in self.db["autoapply_job_queue"]}

    def test_review_companies_are_never_released(self):
        got = self.run_queue([(target("Anthropic", mode="review"), job(1)), (target("OpenAI"), job(2))], True)
        self.assertEqual(got, {"Anthropic": ("prepared", "legacy"), "OpenAI": ("submit_requested", "standing_rule")})

    def test_without_submit_nothing_is_released(self):
        self.assertEqual(self.run_queue([(target("OpenAI"), job(2))], False), {"OpenAI": ("prepared", "legacy")})

    def test_personal_certification_is_held(self):
        got = self.run_queue([(target("OpenAI"), job(2))], True, "I have personally completed this application")
        self.assertEqual(got, {"OpenAI": ("prepared", "legacy")})

    def test_later_graduates_only_is_skipped(self):
        got = self.run_queue([(target("Scale"), job(2))], True, "I confirm that my graduation date will be either Fall 2026 or Spring 2027")
        self.assertEqual(got["Scale"][0], "skipped")

    def test_own_words(self):
        got = c.own_words([{"label": "Why?", "value": "AI", "source": "ai_drafted"}, {"label": "Name", "value": "A", "source": "profile"}])
        self.assertEqual([f["value"] for f in got], [None, "A"])

    def test_agreements_and_other_gpas_are_not_answered(self):
        import greenhouse_adapter as gh
        p = gh.Profile(gpa="3.6")
        opts = [{"label": "N/A", "value": 1}, {"label": "3.6 out of 4.0", "value": 2}]
        self.assertEqual(gh._resolve_one("gpa", "s", opts, p, "GPA (Doctorate)"), (1, "matched"))
        self.assertEqual(gh._resolve_one("gpa", "s", opts, p, "GPA (Graduate)"), (1, "matched"))
        self.assertNotEqual(gh._resolve_one("gpa", "s", opts, p, "GPA (Undergraduate)")[0], 1)
        self.assertEqual(gh._resolve_one("data_consent", "s", [{"label": "I acknowledge", "value": 1}], p, "Arbitration Agreement"), (None, "user_needed"))

    def test_greenhouse_gets_the_resume_pdf(self):
        import greenhouse_adapter as gh
        q = [{"label": "Resume/CV", "required": True, "fields": [{"name": "resume", "type": "input_file"}, {"name": "resume_text", "type": "textarea"}]}]
        got = gh.resolve(q, gh.Profile(resume_url="https://x/resume.pdf", resume_text="words"))["resolved"][0]
        self.assertEqual((got.name, got.value, got.source), ("resume", "https://x/resume.pdf", "file"))

    def test_already_submitted_is_untouched(self):
        self.db["jobs"] = [{"id": "j", "url": "https://x/2"}]
        self.db["autoapply_job_queue"] = [{"id": "z", "user_id": "me", "job_id": "j", "status": "submitted",
                                           "company_name": "OpenAI", "authorization_source": "direct_click"}]
        self.assertEqual(self.run_queue([(target("OpenAI"), job(2))], True), {"OpenAI": ("submitted", "direct_click")})

    def test_park_old_spares_the_campaign(self):
        self.db["autoapply_job_queue"] = [
            {"id": str(i), "user_id": "me", "status": "waiting_for_browser",
             "answers": {"campaign": c.CAMPAIGN} if i == 0 else None} for i in range(1500)]
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as d, mock.patch.object(c, "ROOT", pathlib.Path(d)), mock.patch("builtins.print"):
            c.park_old(self.client, "me")
            self.assertEqual(len(list(pathlib.Path(d, ".qa").iterdir())), 1)
        left = [r["id"] for r in self.db["autoapply_job_queue"] if r["status"] == "waiting_for_browser"]
        self.assertEqual(left, ["0"])


if __name__ == "__main__":
    unittest.main()
