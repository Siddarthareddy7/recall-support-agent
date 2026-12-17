"""Store rated actions and local review tickets, scoped to demo profiles."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from support_metrics import install_events


class History:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS feedback (
                    id INTEGER PRIMARY KEY, customer TEXT NOT NULL,
                    topic TEXT NOT NULL, action TEXT NOT NULL,
                    worked INTEGER NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS tickets (
                    id INTEGER PRIMARY KEY, customer TEXT NOT NULL,
                    topic TEXT NOT NULL, reason TEXT NOT NULL,
                    steps TEXT NOT NULL, negative REAL,
                    created TEXT DEFAULT CURRENT_TIMESTAMP,
                    resolved TEXT, closed_through INTEGER
                )
            """)
            db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS one_open_ticket
                ON tickets(customer, topic) WHERE resolved IS NULL
            """)
            db.commit()
            install_events(db)

    def record_message(self, customer, topic, label):
        """Log just the classification, never the message or model prompt."""
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("""
                    INSERT INTO support_events(kind, customer, topic, sentiment)
                    VALUES ('message', ?, ?, ?)
                """, (customer, topic, label))

    def events(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute("SELECT * FROM support_events ORDER BY id")]

    def save(self, customer, topic, action, worked):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(
                "INSERT INTO feedback (customer,topic,action,worked) VALUES (?,?,?,?)",
                (customer, topic, action, int(worked)),
            )
            db.commit()

    def recent(self, customer, topic=None):
        query = "SELECT * FROM feedback WHERE customer=?"
        params = [customer]
        if topic:
            query += " AND topic=?"
            params.append(topic)
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(query + " ORDER BY id DESC LIMIT 30", params)
            return [dict(row) for row in rows]

    def failures(self, customer, topic):
        """Distinct failed actions since the last success or ticket resolution."""
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("""
                SELECT action FROM feedback
                WHERE customer=:customer AND topic=:topic AND worked=0
                  AND id > COALESCE((SELECT MAX(id) FROM feedback
                      WHERE customer=:customer AND topic=:topic AND worked=1), 0)
                  AND id > COALESCE((SELECT MAX(closed_through) FROM tickets
                      WHERE customer=:customer AND topic=:topic), 0)
                GROUP BY action ORDER BY MIN(id)
            """, {"customer": customer, "topic": topic})
            return [row[0] for row in rows]

    def tickets(self, customer, topic=None):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("""
                SELECT * FROM tickets WHERE customer=? AND (? IS NULL OR topic=?)
                ORDER BY resolved IS NULL DESC, id DESC
            """, (customer, topic, topic))
            return [dict(row) | {"steps": json.loads(row["steps"])} for row in rows]

    def open_ticket(self, customer, topic, reason, steps, negative):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            with db:
                db.execute("""
                    INSERT INTO tickets(customer,topic,reason,steps,negative)
                    VALUES (?,?,?,?,?)
                    ON CONFLICT(customer,topic) WHERE resolved IS NULL DO NOTHING
                """, (customer, topic, reason, json.dumps(steps), negative))
                row = db.execute("""
                    SELECT * FROM tickets WHERE customer=? AND topic=? AND resolved IS NULL
                """, (customer, topic)).fetchone()
                return dict(row) | {"steps": json.loads(row["steps"])}

    def resolve_ticket(self, customer, ticket_id):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("""
                    UPDATE tickets SET resolved=CURRENT_TIMESTAMP,
                        closed_through=COALESCE((SELECT MAX(id) FROM feedback),0)
                    WHERE id=? AND customer=? AND resolved IS NULL
                """, (ticket_id, customer))
