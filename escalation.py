"""Explainable review rules. These thresholds are demo settings."""
import re

FAILURE_LIMIT = 2
NEGATIVE_THRESHOLD = 0.80


def requests_human(message):
    text = message.lower().replace("’", "'").strip()
    clauses = re.split(r"[.!?;]|\bbut\b", text)
    return any(_direct_request(clause.strip()) for clause in clauses if clause.strip())


def _direct_request(text):
    if re.search(r"\b(no need|no human|never|don't|dont|without|do not|not to|not want)\b", text):
        return False
    return bool(re.search(
        r"\b(escalate|human (?:agent|support|help|review)|live agent|"
        r"(?:speak|talk|chat|connect|transfer|put me through)(?: me)? (?:to|with) "
        r"(?:(?:a|an|the|real|live|human|support|customer service) )*"
        r"(?:person|someone|agent|representative|human|manager|supervisor|support)|"
        r"(?:need|want|request|get) (?:a |an )?(?:real )?(?:human|representative|agent|supervisor))\b",
        text,
    ) or re.fullmatch(r"(?:a )?(?:human|agent|representative)(?: please)?[.!?]*", text))


def reason_for(*, direct, failures, negative):
    if direct:
        return "Customer requested human support."
    if len(set(failures)) >= FAILURE_LIMIT:
        return f"{len(set(failures))} different fixes were marked unsuccessful."
    if failures and negative is not None and negative >= NEGATIVE_THRESHOLD:
        return f"A fix failed and the next message scored {negative:.0%} negative."
    return None


def ticket_number(ticket):
    return f"RC-{ticket['id']:04d}"
