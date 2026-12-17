"""Regression tests for optional local history and profile-aware support."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from customer_context import Context, redact, setup_tip
from memory import History


class ContextTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "support.sqlite"
        self.db = History(path)
        self.ctx = Context(path)
        env = patch.dict(os.environ, RECALL_DB=str(path))
        env.start()
        self.addCleanup(env.stop)

    def launch(self):
        self.app = AppTest.from_file("app.py", default_timeout=40).run()
        self.assertFalse(self.app.exception)
        return self.app

    def click(self, label):
        next(b for b in self.app.button if b.label == label).click().run()
        self.assertFalse(self.app.exception)

    def test_os_network_and_version(self):
        self.ctx.save_setup("maya", "Pixel", "Android 14", "Home", "3.2")
        p = Context(self.db.path).setup("maya")
        self.assertIn("Google Play", setup_tip("App crash", p))
        self.assertIn("3.2", setup_tip("App crash", p))
        self.assertIn("Home", setup_tip("Wi-Fi", p))
        self.assertIn("Pixel", setup_tip("Sign-in", p))
        self.assertEqual(setup_tip("Wi-Fi", self.ctx.setup("arjun")), "")
        self.ctx.save_setup("maya", "", "", "", "")
        self.assertEqual(setup_tip("App crash", self.ctx.setup("maya")), "")

    def test_redaction_and_isolation(self):
        self.ctx.append("maya", "c1", "Sign-in", [("Customer", "OTP: 777777, a@b.co")])
        self.assertNotIn("777777", str(self.ctx.transcript("maya", "c1")))
        self.assertNotIn("a@b.co", str(self.ctx.transcript("maya", "c1")))
        self.assertNotIn("1234", redact("1234 5678 9012 3456"))
        self.assertEqual(self.ctx.transcript("priya", "c1"), [])
        self.ctx.forget("arjun", "c1")
        self.assertEqual(len(self.ctx.threads("maya")), 1)
        self.ctx.forget("maya", "c1")
        self.assertEqual(self.ctx.threads("maya"), [])

    def test_attention_resets_by_issue(self):
        for i in range(2):
            self.db.record_message("maya", "Wi-Fi", "Negative")
        self.assertTrue(self.ctx.needs_attention("maya", "Wi-Fi"))
        self.assertFalse(self.ctx.needs_attention("maya", "Payment"))
        self.assertFalse(self.ctx.needs_attention("arjun", "Wi-Fi"))
        self.db.save("maya", "Wi-Fi", "Reconnect", True)
        self.assertFalse(self.ctx.needs_attention("maya", "Wi-Fi"))
        self.assertEqual(self.ctx.tones("maya"), ["Negative"] * 2)

    def test_archive_reload_and_followup(self):
        app = self.launch()
        self.click("My payment failed")
        self.assertEqual(self.ctx.threads("maya"), [])
        app.toggle(key="archive_maya").set_value(True).run()
        app.text_input(key="maya_os").set_value("Android 14")
        self.click("Save setup")
        self.click("The app keeps crashing")
        self.click("Try another fix")
        app.chat_input[0].set_value("That worked").run()
        self.assertFalse(app.exception)
        chat = self.ctx.threads("maya")[0]["chat"]
        turns = self.ctx.transcript("maya", chat)
        self.assertEqual(len(turns), 4)
        self.assertIn("Google Play", str(turns))
        self.assertIn("That worked", str(turns))
        self.assertNotIn("My payment failed", str(turns))
        app = self.launch()
        self.click("Continue App crash in a new chat")
        self.assertTrue(any("follow-up is ready" in s.value for s in app.success))
        self.assertIn("last time", app.session_state["turns"][0]["reply"].message)
        app.selectbox(key="profile").select("Priya Kumar").run()
        self.assertFalse(app.exception)
        self.assertFalse(any(chat in str(t.value) for t in app.text))
        self.assertEqual(app.text_input(key="priya_os").value, "")

    def test_history_review_and_private_chat(self):
        app = self.launch()
        app.toggle(key="archive_maya").set_value(True).run()
        self.click("My Wi-Fi keeps dropping")
        self.click("New chat")
        self.click("My Wi-Fi keeps dropping")
        self.assertFalse(self.db.tickets("maya"))
        self.click("Request local review")
        self.assertEqual(self.db.tickets("maya")[0]["topic"], "Wi-Fi")
        threads = self.ctx.threads("maya")
        events = self.db.events()
        app.toggle(key="memory").set_value(False).run()
        self.click("The app keeps crashing")
        self.assertEqual(self.ctx.threads("maya"), threads)
        self.assertEqual(self.db.events(), events)
