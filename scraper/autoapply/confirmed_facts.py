"""Last check on answers the person has confirmed: visa sponsorship and self-identification.

A wrong sponsorship answer gets an application thrown out, so it is settled here,
from the profile, whatever an earlier step guessed.
"""
import re

_NEEDS = re.compile(r"sponsor|work visa|visa transfer", re.I)
_WITHOUT = re.compile(r"without\b[^?.]{0,60}\bsponsor", re.I)
_MOVING = re.compile(r"relocat", re.I)
_EXPLAIN = re.compile(r"\b(explain|which|what|type|if (yes|so))\b", re.I)

# fact -> (question, words an option must contain, best first)
_SELF = [
    ("pronouns", re.compile(r"pronoun", re.I), {"he/him": ["he/him", "he / him", "he, him"]}),
    ("race", re.compile(r"hispanic|latin[oax]", re.I), None),
    ("orientation", re.compile(r"sexual orientation", re.I), {"straight": ["heterosexual", "straight"]}),
    ("gender", re.compile(r"\bgender\b|^sex$", re.I), {"male": ["male", "man"]}),
    ("race", re.compile(r"\brace\b|racial|ethnic", re.I), {"black or african american": ["black", "african american"]}),
    ("veteran", re.compile(r"veteran", re.I), {"not a protected veteran": ["not a protected veteran", "not a veteran", "no"]}),
]


_HEARD = re.compile(r"(hear|heard|learn|learned|find out|found out) (about|of)|^source$", re.I)
# Best first. A company's own event, or one that needs details, is left alone.
_EVENTS = ["afro ?tech", "nsbe|national society of black engineers",
           r"recruiting event|career fair|hiring event|recruitment event", r"^conference\b", r"^in[- ]person event"]


def event_option(options):
    for event in _EVENTS:
        for o in options:
            label = str(o.get("label", "")).strip()
            if re.search(event, label, re.I) and not re.search(r"below|specify", label, re.I):
                return o.get("value", o.get("label"))
    return None


def _pick(options, words):
    for word in words:
        for o in options:
            if re.match(rf"(i am |i'm |i identify as )?(a |an )?{re.escape(word)}\b", str(o.get("label", "")).strip(), re.I):
                return o.get("value", o.get("label"))
        for o in options:
            if re.search(rf"\b{re.escape(word)}\b", str(o.get("label", "")), re.I):
                return o.get("value", o.get("label"))
    return None


def _set(field, value, source):
    if value is not None:
        field["value"], field["source"] = value, source


def _sponsorship(field, label, options):
    if _WITHOUT.search(label):
        _set(field, _pick(options, ["yes"]) if options else "Yes, I'm a U.S. citizen and don't need sponsorship.", "matched")
    elif _MOVING.search(label):
        if field.get("source") == "matched":
            field["value"], field["source"] = None, "user_needed"
    elif options:
        value = _pick(options, ["no", "none", "i do not", "i don't"])
        if value is None:
            field["value"], field["source"] = None, "user_needed"
        _set(field, value, "matched")
    elif not _EXPLAIN.search(label):
        both = re.search(r"authori[sz]ed", label, re.I)
        _set(field, "I'm a U.S. citizen, so I'm authorized to work and don't need sponsorship." if both else "No", "matched")


def apply(fields, profile):
    facts = getattr(profile, "custom_answers", None) or {}
    said = {
        "pronouns": getattr(profile, "pronouns", "") or "",
        "gender": facts.get("__fact:gender_preference", ""),
        "race": facts.get("__fact:race_preference", ""),
        "orientation": facts.get("__fact:sexual_orientation_preference", ""),
        "veteran": facts.get("__fact:veteran_preference", ""),
    }
    hispanic = str(facts.get("__fact:ethnicity_preference", "")).strip().lower()
    for f in fields:
        label, options = str(f.get("label") or ""), f.get("values") or []
        if "file" in str(f.get("type") or "") or len(label) > 400:
            continue
        if _NEEDS.search(label) and getattr(profile, "require_sponsorship", None) is False:
            _sponsorship(f, label, options)
            continue
        if facts.get("__fact:source_events") and options and _HEARD.search(label):
            _set(f, event_option(options), "matched")
            continue
        for fact, question, choices in _SELF:
            if not question.search(label.replace("VeteranStatus", "Veteran Status")):
                continue
            if choices is None:  # "Are you Hispanic/Latino?"
                yes_no = _pick(options, ["no"]) if options else "No"
                if hispanic == "no" and yes_no is not None and not re.search(r"\brace\b", label, re.I):
                    _set(f, yes_no, "eeo")
                    break
                continue
            words = choices.get(str(said[fact]).strip().lower())
            if words:
                _set(f, _pick(options, words) if options else said[fact], "eeo")
            break
    return fields
