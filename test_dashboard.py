"""Local tests for the report, historical import, and Streamlit integration."""
from datetime import date
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from support_dashboard import case_table
from memory import History
from support_metrics import summarize, percent, CLOSED, FIXED, WAITING


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "local.sqlite"

    def test_import_ratings_once(self):
        db = sqlite3.connect(self.path)
        db.executescript("""
            CREATE TABLE feedback(id INTEGER PRIMARY KEY, customer TEXT, topic TEXT,
                action TEXT, worked INTEGER, created TEXT);
            INSERT INTO feedback VALUES
                (1,'maya','Wi-Fi','first',0,'2026-12-15 18:29:59'),
                (2,'maya','Wi-Fi','second',1,'2026-12-15 18:30:01');
        """)
        db.close()
        History(self.path)
        events = History(self.path).events()
        self.assertEqual(len(events), 2)
        result = summarize(events)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["resolved"], 1)
        self.assertEqual(result["sentiment"], {})
        self.assertEqual(summarize(events, since=date(2026, 12, 16))["total"], 0)

    def test_resolution_and_export(self):
        db = History(self.path)
        db.record_message("maya", "Wi-Fi", "Negative")
        db.save("maya", "Wi-Fi", "first", False)
        db.save("maya", "Wi-Fi", "second", True)
        db.record_message("maya", "Wi-Fi", "Neutral")
        ticket = db.open_ticket("maya", "Wi-Fi", "requested", [], None)
        db.open_ticket("maya", "Wi-Fi", "duplicate", [], None)
        db.record_message("arjun", "Payment", "Negative")
        before = summarize(db.events())
        self.assertEqual(before["total"], 3)
        self.assertEqual(before["statuses"][WAITING], 1)
        db.resolve_ticket("maya", ticket["id"])
        after = summarize(db.events(), "maya")
        self.assertEqual(after["statuses"], {FIXED: 1, CLOSED: 1})
        self.assertEqual(after["escalated"], 1)
        self.assertEqual(after["ratings"], 2)
        self.assertEqual(percent(after["resolved"], after["total"]), "100%")
        self.assertEqual(percent(0, 0), "—")
        csv = case_table(after["cases"], {"maya": "Maya Rao"}).to_csv(index=False)
        self.assertEqual(csv.count("Maya Rao"), 2)
        self.assertIn("RC-0001", csv)
        self.assertNotIn("Payment", csv)

    def test_message_dates_and_no_topic(self):
        db = History(self.path)
        db.record_message("maya", None, "Unclear")
        db.record_message("maya", "Payment", "Negative")
        db.record_message("maya", "Payment", "Positive")
        events = db.events()
        events[0]["created"] = "2026-12-15 18:29:59"
        events[1]["created"] = "2026-12-15 18:30:00"
        events[2]["created"] = "2026-12-16 01:00:00"
        self.assertEqual(summarize(events)["total"], 1)
        result = summarize(events, since=date(2026, 12, 16))
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["sentiment"], {"Negative": 1, "Positive": 1})

    def test_chat_analytics_no_duplicates_or_raw_text(self):
        with patch.dict(os.environ, RECALL_DB=str(self.path)):
            app = AppTest.from_file("app.py", default_timeout=35).run()
            self.assertFalse(app.exception)
            app.chat_input[0].set_value("My Wi-Fi keeps dropping").run()
            next(b for b in app.button if b.label == "Try another fix").click().run()
            app.chat_input[0].set_value("It worked!").run()
            app.selectbox(key="report_period").select("Last 7 days").run()
            app.button(key="refresh_report").click().run()
            self.assertFalse(app.exception)
            events = History(self.path).events()
            self.assertNotIn("keeps dropping", str(events))
            result = summarize(events)
            self.assertEqual(result["sentiment"], {"Negative": 1, "Positive": 1})
            self.assertEqual(result["total"], 1)
            self.assertEqual(result["resolved"], 1)
            self.assertEqual(app.dataframe[0].value["Rated steps"].tolist(), [2])
            app.selectbox(key="report_profile").select("Arjun Shah").run()
            self.assertEqual(len(app.dataframe), 0)
            app.toggle(key="memory").set_value(False).run()
            app.chat_input[0].set_value("My payment failed").run()
            self.assertFalse(app.exception)
            self.assertEqual(History(self.path).events(), events)
