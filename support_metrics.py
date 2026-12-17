"""Reconstruct support cases from a local event log. No API calls or chat text."""
from collections import Counter
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
OPEN = "Troubleshooting"
WAITING = "Awaiting review"
FIXED = "Fix worked"
CLOSED = "Review resolved"


def install_events(db):
    """Import existing outcomes once. Triggers keep new outcomes in transaction order."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='support_events'").fetchone():
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='support_events'").fetchone():
            return
        db.execute("""
            CREATE TABLE support_events (
                id INTEGER PRIMARY KEY, kind TEXT NOT NULL, customer TEXT NOT NULL,
                topic TEXT, sentiment TEXT, ticket_id INTEGER,
                created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("""
            INSERT INTO support_events (kind, customer, topic, ticket_id, created)
            SELECT kind, customer, topic, ticket_id, stamp FROM (
                SELECT CASE WHEN worked THEN 'worked' ELSE 'failed' END AS kind,
                       customer, topic, NULL AS ticket_id, created AS stamp, 1 AS rank, id
                FROM feedback
                UNION ALL
                SELECT 'escalated', customer, topic, id, created, 2, id FROM tickets
                UNION ALL
                SELECT 'closed', customer, topic, id, resolved, 3, id FROM tickets
                WHERE resolved IS NOT NULL
            ) ORDER BY stamp, rank, id
        """)
        db.execute("""
            CREATE TRIGGER log_rating AFTER INSERT ON feedback BEGIN
                INSERT INTO support_events(kind,customer,topic,created)
                VALUES(CASE WHEN NEW.worked THEN 'worked' ELSE 'failed' END,
                       NEW.customer,NEW.topic,NEW.created);
            END
        """)
        db.execute("""
            CREATE TRIGGER log_escalation AFTER INSERT ON tickets BEGIN
                INSERT INTO support_events(kind,customer,topic,ticket_id,created)
                VALUES('escalated',NEW.customer,NEW.topic,NEW.id,NEW.created);
            END
        """)
        db.execute("""
            CREATE TRIGGER log_resolution AFTER UPDATE OF resolved ON tickets
            WHEN OLD.resolved IS NULL AND NEW.resolved IS NOT NULL BEGIN
                INSERT INTO support_events(kind,customer,topic,ticket_id,created)
                VALUES('closed',NEW.customer,NEW.topic,NEW.id,NEW.resolved);
            END
        """)


def local_time(stamp):
    return datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc).astimezone(IST)


def summarize(events, customer=None, since=None):
    """Group before filtering so a later rating cannot split one case into two."""
    active = {}
    cases = []
    sentiments = Counter()
    for event in events:
        if customer and customer != event["customer"]:
            continue
        when = local_time(event["created"])
        topic, kind = event["topic"], event["kind"]
        if kind == "message" and (since is None or when.date() >= since):
            sentiments[event["sentiment"]] += 1
        if not topic:
            continue  # unclassified chat still counts towards message tone
        key = (event["customer"], topic)
        if key not in active:
            active[key] = {
                "customer": key[0], "topic": topic, "opened": when, "status": OPEN,
                "ratings": 0, "ticket": None,
            }
            cases.append(active[key])
        case = active[key]
        if kind in ("worked", "failed"):
            case["ratings"] += 1
        if kind == "escalated":
            case.update(status=WAITING, ticket=event["ticket_id"])
        elif kind in ("closed", "worked"):
            case["status"] = CLOSED if kind == "closed" else FIXED
            del active[key]

    if since:
        cases = [case for case in cases if case["opened"].date() >= since]
    statuses = Counter(c["status"] for c in cases)
    topics = Counter(c["topic"] for c in cases)
    return {
        "cases": cases, "topics": topics, "sentiment": sentiments,
        "statuses": statuses, "total": len(cases),
        "resolved": statuses[FIXED] + statuses[CLOSED],
        "escalated": sum(c["ticket"] is not None for c in cases),
        "ratings": sum(c["ratings"] for c in cases),
    }


def percent(value, total):
    return f"{value / total:.0%}" if total else "—"
