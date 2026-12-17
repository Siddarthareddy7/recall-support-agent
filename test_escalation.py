"""Run with python -m unittest -v. Use temporary SQLite files only."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from streamlit.testing.v1 import AppTest

import agent
from escalation import requests_human, reason_for, ticket_number
from memory import History


class ReviewTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "cases.db"
        self.db = History(self.path)

    def test_rules(self):
        for message in ["Please escalate this", "Can I talk to a person?",
                        "I need a human", "connect me with a live agent",
                        "I cannot log in. I want a human agent."]:
            self.assertTrue(requests_human(message), message)
        for message in ["Don't escalate this", "I don't want a human agent",
                        "I need a password reset", "No need to escalate"]:
            self.assertFalse(requests_human(message), message)
        self.assertIsNone(reason_for(direct=False, failures=[], negative=0.99))
        self.assertIsNone(reason_for(direct=False, failures=["A", "A"], negative=0.79))
        self.assertIsNotNone(reason_for(direct=False, failures=["A"], negative=0.80))

    @patch("services.request_json", side_effect=AssertionError("Unexpected cloud request"))
    def test_direct_request_is_local_and_idempotent(self, api):
        first = agent.answer("I want a human", "maya", self.db, cloud=True, groq=True)
        self.assertEqual(first.topic, "General")
        self.assertIsNotNone(first.ticket_id)
        other = agent.answer("Please escalate", "maya", History(self.path))
        self.assertEqual(first.ticket_id, other.ticket_id)
        self.assertEqual(len(self.db.tickets("maya")), 1)
        self.assertFalse(self.db.tickets("arjun"))
        self.assertTrue(agent.answer("my payment failed", "maya", self.db).action)
        api.assert_not_called()

    def test_simultaneous_requests(self):
        def create(_):
            return self.db.open_ticket("maya", "Wi-Fi", "Requested", [], None)["id"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(len(set(pool.map(create, range(6)))), 1)

    def test_negative_followup_after_failure(self):
        first = agent.answer("wifi", "maya", self.db, negative=0.99)
        self.assertIsNone(first.ticket_id)
        agent.remember(self.db, "maya", first, False)
        self.assertIsNone(agent.answer("login", "maya", self.db, negative=0.98).ticket_id)
        self.assertIsNone(agent.answer("wifi", "priya", self.db, negative=0.98).ticket_id)
        reply = agent.answer("I am so angry", "maya", self.db, current="Wi-Fi", negative=0.86)
        self.assertIn("86%", reply.review_reason)
        self.assertEqual(len(self.db.tickets("maya")), 1)
        self.assertIsNone(reply.action)

    def test_success_and_resolution_boundaries(self):
        a, b, _ = agent.GUIDES["Payment"][1]
        for action, worked in [(a, False), (b, True), (b, False)]:
            self.db.save("maya", "Payment", action, worked)
        self.assertEqual(self.db.failures("maya", "Payment"), [b])
        self.db.save("maya", "Payment", a, False)
        reply = agent.answer("payment", "maya", self.db)
        self.db.resolve_ticket("priya", reply.ticket_id)
        self.assertFalse(self.db.tickets("maya")[0]["resolved"])
        self.db.resolve_ticket("maya", reply.ticket_id)
        self.assertTrue(self.db.tickets("maya")[0]["resolved"])
        self.assertEqual(self.db.failures("maya", "Payment"), [])
        self.assertEqual(agent.answer("payment", "maya", self.db).action, a)
        newer = agent.answer("Escalate my payment issue", "maya", self.db)
        self.assertNotEqual(newer.ticket_id, reply.ticket_id)

    def test_private_chat_does_not_store_or_retrieve(self):
        private = agent.answer("Please escalate this issue", "maya", self.db, memory=False)
        self.assertTrue(private.review_reason)
        self.assertFalse(self.db.tickets("maya"))
        agent.answer("I want a human for wifi", "maya", self.db)
        self.assertTrue(agent.answer("wifi", "maya", self.db, memory=False).action)
        result = agent.answer("wifi", "maya", self.db, memory=False, current="Wi-Fi",
                              tried=agent.GUIDES["Wi-Fi"][1][:2])
        self.assertTrue(result.review_reason)
        self.assertIsNone(result.ticket_id)

    def test_open_ticket_moves_above_customer_memory(self):
        self.db.save("maya", "Wi-Fi", "Reconnect", False)
        with patch.dict(os.environ, RECALL_DB=str(self.path)):
            app = AppTest.from_file("app.py", default_timeout=25).run()

            def position(title):
                return next(i for i, item in enumerate(app.markdown) if item.value.endswith(title))

            self.assertLess(position("Customer memory"), position("Review queue"))
            app.chat_input[0].set_value("Please escalate my Wi-Fi issue").run()
            self.assertFalse(app.exception)
            self.assertLess(position("Review queue"), position("Customer memory"))
            self.assertTrue(any(c.value.startswith("Opened ") and c.value.endswith(" IST")
                                for c in app.caption))
            app.toggle(key="memory").set_value(False).run()
            self.assertFalse(app.exception)
            self.assertFalse(any(m.value.endswith(("Customer memory", "Review queue"))
                                 for m in app.markdown))

    def test_queue_walkthrough(self):
        def click(label):
            next(b for b in app.button if b.label == label).click().run()
            self.assertFalse(app.exception)
        with patch.dict(os.environ, RECALL_DB=str(self.path)):
            app = AppTest.from_file("app.py", default_timeout=25).run()
            click("I can’t sign in")
            click("Try another fix")
            self.assertFalse(self.db.tickets("maya"))
            app.chat_input[0].set_value("It didn't work").run()
            self.assertFalse(app.exception)
            ticket = self.db.tickets("maya")[0]
            self.assertEqual(ticket["topic"], "Sign-in")
            self.assertEqual(len(ticket["steps"]), 2)
            self.assertFalse(any(b.label == "Try another fix" for b in app.button))
            click("New chat")
            click("I can’t sign in")
            self.assertEqual(len(self.db.tickets("maya")), 1)
            click("Resolve " + ticket_number(ticket))
            self.assertTrue(self.db.tickets("maya")[0]["resolved"])
            click("I can’t sign in")
            self.assertTrue(app.session_state["turns"][-1]["reply"].action)
