#!/usr/bin/env python3

"""Privacy rules shared by the sampler and the review gate."""
import re

# Topics that never reach a card or the model, even from an allowlisted
# project: health, family, finances, faith, HR and personnel matters.
SENSITIVE = re.compile(
    # health
    r"\b(health\w*|medical|medicat\w*|medicine|diagnos\w*|doctor|dr\.|physician|nurse|clinic\w*|hospital|therap\w*|"
    r"counsel\w*|symptom\w*|prescri\w*|tablets?|pills?|dos(e|age)|supplements?|vitamins?|appointment|surgery|"
    r"injur\w*|pain|bandage|crutches|test results|lab results|blood|allerg\w*|\w+ologist|\w+iatrist|telehealth|"
    r"insurance|pregnan\w*|"
    # family
    r"wife|husband|spouse|daughter|son|kids?|child(ren)?|mom|dad|mother|father|family|parents?|"
    # finances
    r"salary|payroll|mortgage|loan|debt|tax(es)?|bank(ing)?|budget|invoice|credit card|net worth|401k|paycheck|"
    # faith
    r"church|faith|pray\w*|sermon|bible|god|pastor|ministry|hymn\w*|psalm\w*|psalter|worship|"
    # HR, personnel, job search, legal
    r"hr|performance review|pip|layoff\w*|fired|terminat\w*|disciplin\w*|resign\w*|compensation|"
    r"hir(e|ed|es|ing)|new hire|onboarding|headcount|reorg\w*|direct reports?|job description|org chart|"
    r"underperform\w*|escalat\w*|apolog\w*|churn\w*|interview(s|ed|ing)?|resume|job (search|tracker|offer)|recruit\w*|outside[ -]activit\w*|legal|lawyer|attorney)\b",
    re.IGNORECASE,
)
# Credentials pasted into a chat never go to the model.
SECRET = re.compile(
    r"(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}|xox[abprs]-[\w-]{10,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY|\b(password|passwd|secret|token|api[_ -]?key)\s*[:=]\s*\S{6,}|"
    r"\b(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{40,}\b)",
    re.IGNORECASE,
)
DASHES = re.compile("[\u2014\u2013]")

QUALITATIVE_IDS = ("catchphrase", "promotion", "weirdly_good_at", "signature_move", "smallest_hill",
                   "biggest_move_1", "biggest_move_2", "biggest_move_3", "summary")


def is_sensitive(text):
    return bool(text and SENSITIVE.search(text))


def has_secret(text):
    return bool(text and SECRET.search(text))
