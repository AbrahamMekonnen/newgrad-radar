from datetime import date

import pytest

import social_work as sw


@pytest.mark.parametrize("title,ok", [
    ("Medical Social Worker - BSW", True), ("Clinical Social Worker, BSW", True), ("Case Manager", True),
    ("Foster Care Case Manager", True), ("Care Coordinator, Remote", True), ("Victim Advocate", True),
    ("Senior Services Case Manager", True), ("Housing Navigator", True), ("Housing Specialist", True),
    ("Social Worker LCSW", False), ("Clinical Social Worker", False), ("RN Case Manager", False),
    ("Personal Injury Case Manager III", False), ("Case Manager Supervisor", False), ("Social Work Intern", False),
    ("Software Engineer", False), ("Sr. Social Worker", False), ("Social Worker MSW Home Health", False),
    ("Social Worker, BSW or MSW", True), ("Oncology Social Worker LLMSW", False),
])
def test_titles(title, ok):
    assert sw.title_matches(title) is ok


def test_degree_rules():
    assert sw.assess("Case Manager", "Master's degree in Social Work required.") is None
    assert "bachelors_ok" in sw.assess("Case Manager", "Bachelor's degree required; Master's degree preferred.")["badges"]
    assert "bachelors_ok" in sw.assess("Social Worker BSW", "")["badges"]
    assert sw.assess("Case Manager", "")["badges"] == ["check_degree"]


def test_license():
    assert "license_needed" in sw.assess("Social Worker", "BSW required. LBSW license required in Texas.")["badges"]
    assert "license_needed" not in sw.assess("Social Worker", "BSW required. LSW preferred.")["badges"]


def test_years():
    assert sw.years_required("Minimum of 2 years of social work experience") == 2
    assert sw.years_required("One (1) year minimum experience") == 1
    assert sw.years_required("two years experience preferred") is None
    assert sw.assess("Case Manager", "Bachelor's degree and 5 years of case management experience") is None


def test_pay():
    assert sw.pay_from_text("Pay: $24.24 - $41.97 hourly")[0] == "$24.24–$41.97 an hour"
    assert sw.pay_from_text("$63,086.00 - $85,176.00")[1:] == (63086, 85176)
    assert sw.pay_from_text("a $7,500 bonus")[0] is None


def test_location():
    assert sw.clean_location("Remote-IL", None) == ("Remote-IL, IL", True)
    assert sw.clean_location("Charleston, West Virginia", None)[0].endswith(", WV")
    assert sw.clean_location("Flower Hospital", "OH")[0] == "Flower Hospital, OH"
    assert sw.clean_location("Lynn, Massachusetts", None)[0] == "Lynn, MA"
    assert sw.clean_location("Fort Riley, Kansas, Kansas", None)[0] == "Fort Riley, KS"
    assert sw.clean_location("New York, New York", None)[0] == "New York, NY"
    assert sw.clean_location("Norfolk, VA", None) == ("Norfolk, VA", False)


def test_harrisonburg_is_left_out():
    args = ("Agency", "Case Manager", "Harrisonburg, VA", "https://x.org/1", "adzuna", date.today().isoformat(), "Bachelor's degree")
    assert sw.make_job(*args) is None
    assert sw.make_job(args[0], args[1], "Roanoke, VA", *args[3:])["job_field"] == "social_work"


def test_nurse_only_jobs_are_left_out():
    assert sw.assess("Case Manager", "Registered Nurse required. Bachelor's degree in nursing.") is None
    assert sw.assess("Case Manager", "Registered nurse or bachelor's in social work.") is not None


def test_outside_the_us():
    assert sw.make_job("Navy", "Victim Advocate", "Camp Foster, Japan", "https://x.org/1", "usajobs", None, "") is None


def test_adzuna_location():
    assert sw.adzuna_location({"area": ["US", "Virginia", "Bedford County", "Bedford"]}) == "Bedford, VA"
    assert sw.adzuna_location({"area": ["US", "Virginia"]}) == "Virginia"
    assert sw.clean_location("Virginia", None)[0] == "Virginia, VA"
    assert sw.adzuna_location({"area": ["US", "Puerto Rico", "Ponce"]}) is None


def test_rockingham_only_excluded_in_virginia():
    assert sw.EXCLUDED_PLACE.search("Rockingham County, Virginia, US")
    assert sw.EXCLUDED_PLACE.search("Rockingham County, VA")
    assert not sw.EXCLUDED_PLACE.search("Rockingham County, NC")


def test_feed_jobs(monkeypatch):
    rows = [
        {"title": "Case Manager", "url": "https://x/1", "location": "Denver, CO", "posted": date.today().isoformat(), "remote": False, "country": "US", "description": "Bachelor's degree required"},
        {"title": "Case Manager", "url": "https://x/2", "location": "Toronto", "posted": None, "remote": False, "country": "CA", "description": ""},
        {"title": "Case Manager", "url": "https://x/3", "location": "", "posted": None, "remote": False, "country": None, "description": ""},
    ]
    monkeypatch.setitem(sw.FEEDS, "lever", lambda token, wanted, known: (True, rows))
    known = {"https://x/3": {"id": "kept"}}
    name, ok, jobs = sw.from_feed("lever", "t", "Agency", known)
    assert ok and [j["id"] == "kept" for j in jobs] == [False, True]
    assert jobs[0]["source"] == "lever" and "bachelors_ok" in jobs[0]["badges"]


def test_nursing_assistant_titles_are_left_out():
    assert not sw.title_matches("LVN Case Manager")


def test_repeated_state_and_manager_titles():
    assert sw.clean_location("San Jose, CA, California", None)[0] == "San Jose, CA"
    assert not sw.title_matches("Community Health Worker, Manager - Orange County")
    assert sw.title_matches("Case Manager")


def test_dedupe_by_id_and_place():
    row = lambda i, place: {"id": i, "company_slug": "a", "title": "Case Manager", "location": place}
    kept = sw.dedupe([row("1", "Roanoke, VA"), row("1", "Salem, VA"), row("2", "Roanoke, VA"), row("3", "Norfolk, VA")])
    assert [j["id"] for j in kept] == ["1", "3"]
