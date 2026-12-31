import types
import unittest

from autoapply.confirmed_facts import apply

ME = types.SimpleNamespace(require_sponsorship=False, pronouns="He/him", custom_answers={
    "__fact:gender_preference": "Male", "__fact:race_preference": "Black or African American",
    "__fact:ethnicity_preference": "No", "__fact:veteran_preference": "Not a protected veteran",
    "__fact:sexual_orientation_preference": "Straight", "__fact:source_events": "AfroTech, NSBE"})
YN = [{"label": "Yes", "value": 1}, {"label": "No", "value": 0}]


def ans(label, options=(), value=None, source="matched", who=ME):
    return apply([{"label": label, "type": "select", "values": list(options), "value": value, "source": source}], who)[0]["value"]


class Facts(unittest.TestCase):
    def test_sponsorship(self):
        self.assertEqual(ans("Will you now or in the future require company sponsorship to retain or extend your work authorization?", YN, 1), 0)
        three = [{"label": x, "value": x} for x in ("Yes, now", "Yes, in the future", "No")]
        self.assertEqual(ans("Will you now or in the future require immigration sponsorship?", three, "Yes, now"), "No")
        self.assertEqual(ans("Are you legally authorized to work in the United States without sponsorship now or in the future?", YN, 1), 1)
        self.assertEqual(ans("Will you require sponsorship for visa status?", [{"label": x, "value": x} for x in ("OPT", "H1B", "None")]), "None")
        self.assertIsNone(ans("Are you open to (sponsored) relocation to SF?", (), "No"))
        self.assertIn("citizen", ans("Are you currently authorized to work in the United States, and will you require visa sponsorship?"))

    def test_self_identification(self):
        self.assertEqual(ans("Gender", [{"label": x, "value": x} for x in ("Decline To Self Identify", "Female", "Male")], source="eeo"), "Male")
        self.assertEqual(ans("What is your gender identity?", [{"label": x, "value": x} for x in ("Woman", "Man", "Non-binary")]), "Man")
        self.assertEqual(ans("Race", [{"label": x, "value": x} for x in ("White", "Black or African American", "Asian")]), "Black or African American")
        self.assertEqual(ans("Are you Hispanic/Latino?", YN), 0)
        vets = [{"label": "I don't wish to answer", "value": "3"}, {"label": "I identify as one or more of the classifications of a protected veteran", "value": "2"},
                {"label": "I am not a protected veteran", "value": "1"}]
        self.assertEqual(ans("VeteranStatus", vets, "3"), "1")
        self.assertEqual(ans("Are you a protected Veteran?", [{"label": x, "value": x} for x in ("No, I am not a protected veteran", "Yes, I identify as one", "I don't wish to answer")]), "No, I am not a protected veteran")
        self.assertEqual(ans("Pronouns", [{"label": x, "value": x} for x in ("She/her", "He/him", "They/them")]), "He/him")

    def test_heard_at_an_event(self):
        o = lambda *xs: [{"label": x, "value": x} for x in xs]
        q = "How did you hear about us?"
        self.assertEqual(ans(q, o("LinkedIn", "Recruiting Event", "NSBE", "Other"), "LinkedIn"), "NSBE")
        self.assertEqual(ans(q, o("LinkedIn", "Career Fair/Hiring Event"), "LinkedIn"), "Career Fair/Hiring Event")
        self.assertEqual(ans(q, o("Careers site", "EliseAI event or conference", "Event (indicate below)", "On Campus Event"), "Careers site"), "Careers site")

    def test_nothing_saved_changes_nothing(self):
        other = types.SimpleNamespace(require_sponsorship=None, pronouns="", custom_answers={})
        self.assertEqual(ans("Gender", [{"label": "Male", "value": 1}, {"label": "Decline", "value": 2}], 2, who=other), 2)
        self.assertEqual(ans("Will you require sponsorship?", YN, 1, who=other), 1)


if __name__ == "__main__":
    unittest.main()
