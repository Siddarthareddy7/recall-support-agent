"""A small retrieval-based agent. No model training or network needed offline."""
from dataclasses import dataclass, field
import re

from sklearn.feature_extraction.text import TfidfVectorizer

import services
from escalation import NEGATIVE_THRESHOLD, reason_for, requests_human, ticket_number

# Each topic has example vocabulary and a safe, ordered troubleshooting guide.
GUIDES = {
    "Wi-Fi": (
        "wifi disconnects disconnecting drops dropping slow internet offline router "
        "network connection wireless connectivity signal broadband unstable lag disconnections",
        [
            "Turn Wi-Fi off and back on, then reconnect to your usual network.",
            "Move closer to the router and test whether the connection stays stable.",
            "Restart the router if you have permission and nobody else is using it. Wait for the connection lights to settle.",
        ],
    ),
    "Sign-in": (
        "login log in sign in signin password reset locked account access logging "
        "verification code otp signing authentication denied incorrect credentials",
        [
            "Check that you’re using the right email address and that Caps Lock is off.",
            "Try signing in through a private browser window on the official website.",
            "Use the password reset link on the official sign-in page. Keep your code private.",
        ],
    ),
    "Payment": (
        "payment failed card declined debit credit transaction paying checkout billing "
        "charged twice purchase money deducted duplicate pending invoice refund",
        [
            "Check the order and bank transaction status before retrying. Avoid paying again while a charge is pending.",
            "Check your email for an order confirmation and compare the amount and date with your bank statement.",
            "Contact billing through the official help page with your order reference. Never share full card details.",
        ],
    ),
    "App crash": (
        "app crashes crash crashing freezes freezing hangs stops responding opening "
        "launch load loading stuck screen blank close closes startup",
        [
            "Save any open work, close the app completely, then reopen it.",
            "Check for an app update in the official app store and install it if available.",
            "Save your work, restart the device, and try opening the app again.",
        ],
    ),
}


def normalize(text):
    return re.sub(r"\bwi[\s‐‑–-]*fi\b", "wifi", text.lower())


# TF-IDF vectors have unit length. Their dot products are cosine similarities.
vectorizer = TfidfVectorizer(stop_words="english", preprocessor=normalize)
index = vectorizer.fit_transform([words for words, actions in GUIDES.values()])


def similarities(message):
    scores = (index @ vectorizer.transform([message]).T).toarray().ravel()
    return dict(zip(GUIDES, scores.tolist()))


def classify(message):
    scores = similarities(message)
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else None


@dataclass
class Reply:
    message: str
    topic: str | None = None
    action: str | None = None
    source: str = "No match"
    evidence: str = ""
    explanation: str = ""
    warnings: list[str] = field(default_factory=list)
    memory_note: str = ""
    review_reason: str = ""
    ticket_id: int | None = None


def review_reply(history, customer, topic, memory, failures, negative, direct=False,
                 exhausted=False):
    """Return a handoff instead of another action if this case needs review."""
    if memory:
        existing = history.tickets(customer, topic)
        if existing and not existing[0]["resolved"]:
            ticket = existing[0]
            return Reply(f"Ticket {ticket_number(ticket)} is already open for local review.",
                         topic, source="Review queue", review_reason=ticket["reason"],
                         ticket_id=ticket["id"])
    reason = reason_for(direct=direct, failures=failures, negative=negative)
    if not reason and exhausted:
        reason = "No troubleshooting steps remain for this issue."
    if not reason:
        return None
    if not memory:
        return Reply("I recommend human support. Memory is off, so no ticket was saved.",
                     topic, source="Memory off", review_reason=reason)
    ticket = history.open_ticket(customer, topic, reason, failures, negative)
    return Reply(f"I’ve opened {ticket_number(ticket)} for local review of your {topic} issue.",
                 topic, source="Review queue", review_reason=ticket["reason"],
                 ticket_id=ticket["id"])


def answer(message, customer, history, *, memory=True, cloud=False, groq=False,
           current=None, tried=(), hindsight_key=None, groq_key=None, groq_model=None,
           negative=None):
    topic = classify(message)
    direct = requests_human(message)
    repeat = re.search(
        r"\b(same|again|back|previous|last time|still|another|didn['’]?t work|not working|repeat)\b",
        message.lower(),
    )
    if not topic and (direct or repeat or (negative is not None and negative >= NEGATIVE_THRESHOLD)):
        topic = current
    if direct and not topic:
        topic = "General"
    if not topic and repeat and memory:
        previous = history.recent(customer)
        if previous:
            topic = previous[0]["topic"]
    if not topic and not repeat:
        return Reply("Which issue can I help with? I can troubleshoot Wi-Fi, sign-in, payments or an app crash.")

    failures = []
    if topic:
        failures = history.failures(customer, topic) if memory else []
        if topic == current:
            failures = list(dict.fromkeys([*failures, *tried]))
        handoff = review_reply(history, customer, topic, memory, failures, negative, direct)
        if handoff:
            return handoff
    warnings = []
    memory_note = ""
    records = []
    source = "Memory off" if not memory else "No match"
    if memory and cloud:
        try:
            hits = services.Hindsight(customer, key=hindsight_key).recall(message, topic)
            for hit in hits:
                key = hit["topic"]
                if isinstance(key, str) and key in GUIDES and (not topic or key == topic) and hit["action"] in GUIDES[key][1]:
                    records.append(hit)
            if records:
                source = "Hindsight"
        except services.ServiceError as exc:
            if exc.status == 404:
                memory_note = (
                    f"Hindsight couldn’t find the memory resource for recall-demo-{customer} "
                    "(HTTP 404). This can happen before the first save. Using local history "
                    "for this reply. If it continues after saving feedback, check the bank."
                )
            else:
                warnings.append(f"Hindsight recall failed ({exc}). Checking local history.")
    if memory and not records:
        records = history.recent(customer, topic)
        if records:
            source = "SQLite fallback" if cloud else "SQLite"

    if not topic and records:
        topic = records[0]["topic"]
    if topic not in GUIDES:
        return Reply("I need a little context. Was this about Wi-Fi, sign-in, a payment or an app crash?",
                     source=source, warnings=warnings, memory_note=memory_note)

    actions = GUIDES[topic][1]
    # The latest rating wins if the same action has conflicting feedback.
    latest = {}
    for row in records:
        if row["topic"] == topic and row["action"] in actions:
            latest.setdefault(row["action"], row)
    # Closed tickets begin a new cycle. Stale cloud failures must not reopen it.
    if memory and any(t["resolved"] for t in history.tickets(customer, topic)):
        latest = {a: row for a, row in latest.items() if row["worked"] or a in failures}
        if not latest:
            source = "No match"
    skip = set(failures)
    choices = [a for a in actions if a not in skip and (a not in latest or latest[a]["worked"])]
    if not choices:
        attempted = list(dict.fromkeys([*failures, *(a for a in latest if not latest[a]["worked"])]))
        return review_reply(history, customer, topic, memory, attempted, negative, exhausted=True)

    success = next((a for a, row in latest.items() if row["worked"] and a in choices), None)
    if success:
        reason = f"You said this worked for {topic} last time. Let’s try it again."
        evidence = latest[success].get("text") or f"Previously resolved · {success}"
    elif any(not row["worked"] for row in latest.values()):
        reason = f"I’ll skip the steps that didn’t help with {topic}."
        failed = next((row for row in latest.values() if not row["worked"]), None)
        evidence = (failed.get("text") or f"Previously unsuccessful · {failed['action']}") if failed else ""
    else:
        reason = f"Here’s {'another' if skip else 'a first'} step for {topic}."
        evidence = ""

    reply = Reply(reason, topic, success or choices[0], source, evidence, warnings=warnings,
                  memory_note=memory_note)
    if groq:
        try:
            reply.explanation = services.explain(topic, reply.action, reason, evidence,
                                                 key=groq_key, model=groq_model)
        except services.ServiceError as exc:
            warnings.append(f"Groq unavailable ({exc}). Showing the local recommendation.")
    return reply


def remember(history, customer, reply, worked, *, cloud=False, hindsight_key=None):
    history.save(customer, reply.topic, reply.action, worked)
    if cloud:
        try:
            services.Hindsight(customer, key=hindsight_key).retain(reply.topic, reply.action, worked)
            return "Saved to Hindsight and SQLite."
        except services.ServiceError as exc:
            return f"Saved locally only. Hindsight save failed ({exc})."
    return "Saved to SQLite."
