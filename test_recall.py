"""Run with python -m unittest -v. All tests use fictional data and no network."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import agent
from memory import History
import services


class RecallTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "temporary.sqlite"
        self.db = History(self.path)

    def test_topics(self):
        for msg, expected in [("Wi-Fi disconnects", "Wi-Fi"), ("I can’t sign in", "Sign-in"),
                              ("my payment failed", "Payment"), ("app keeps crashing", "App crash"),
                              ("hello", None)]:
            self.assertEqual(agent.classify(msg), expected)

    def test_remembers_across_restarts(self):
        initial = agent.answer("wifi", "maya", self.db)
        agent.remember(self.db, "maya", initial, False)
        second = agent.answer("wifi", "maya", self.db)
        self.assertNotEqual(initial.action, second.action)
        agent.remember(self.db, "maya", second, True)
        result = agent.answer("same issue again", "maya", History(self.path))
        self.assertEqual(result.action, second.action)
        self.assertIn("last time", result.message)
        self.assertIsNone(agent.answer("same issue", "arjun", self.db).topic)
        self.assertEqual(agent.answer("wifi", "maya", self.db, memory=False).action, initial.action)
        self.assertEqual(agent.answer("sign in", "maya", self.db).topic, "Sign-in")

    def test_escalation(self):
        for step in agent.GUIDES["Wi-Fi"][1][:2]:
            result = agent.answer("wifi", "maya", self.db)
            self.assertEqual(result.action, step)
            agent.remember(self.db, "maya", result, False)
        result = agent.answer("wifi", "maya", self.db)
        self.assertIsNone(result.action)
        self.assertIsNotNone(result.ticket_id)
        self.assertEqual(self.db.tickets("maya")[0]["steps"], agent.GUIDES["Wi-Fi"][1][:2])

    @patch.dict(os.environ, HINDSIGHT_API_URL="https://example.invalid", GROQ_API_KEY="test")
    @patch("services.request_json")
    def test_cloud_retrieval_without_sqlite(self, post):
        step = agent.GUIDES["Wi-Fi"][1][1]
        post.return_value = {"success": True}
        services.Hindsight("maya").retain("Wi-Fi", step, True)
        url, _, payload = post.call_args.args
        self.assertTrue(url.endswith("/recall-demo-maya/memories"))
        saved = payload["items"][0]
        post.side_effect = [{"results": [{"text": "The second fix helped.", "metadata": saved["metadata"]}]},
                            {"choices": [{"message": {"content": "Distance affects signal strength."}}]}]
        result = agent.answer("wifi again", "maya", self.db, cloud=True, groq=True)
        self.assertEqual(result.source, "Hindsight")
        self.assertEqual(result.action, step)
        self.assertIn("Distance", result.explanation)
        self.assertIn("second fix", post.call_args.args[2]["messages"][1]["content"])

    @patch.dict(os.environ, HINDSIGHT_API_URL="https://example.invalid", GROQ_API_KEY="test")
    @patch("services.request_json", side_effect=services.ServiceError("offline"))
    def test_outage(self, post):
        first = agent.answer("login", "maya", self.db)
        self.assertIn("locally only", agent.remember(self.db, "maya", first, True, cloud=True))
        result = agent.answer("same problem", "maya", self.db, cloud=True, groq=True)
        self.assertEqual(result.source, "SQLite fallback")
        self.assertEqual(len(result.warnings), 2)

    @patch("services.requests.request")
    def test_session_credentials(self, http):
        def click(label):
            next(b for b in app.button if b.label == label).click().run()
            self.assertFalse(app.exception)

        http.return_value.status_code = 200
        http.return_value.json.side_effect = [
            {"bank_id": "recall-demo-maya", "config": {}, "overrides": {}},
            {"data": [{"id": "openai/gpt-oss-120b"}]}, {"results": []},
            {"choices": [{"message": {"content": "Reconnecting can help."}}]},
            {"success": True},
        ]
        with patch.dict(os.environ, RECALL_DB=str(self.path),
                        HINDSIGHT_API_URL="https://example.invalid"):
            app = AppTest.from_file("app.py", default_timeout=25).run()
            app.text_input(key="input_Hindsight").set_value("hsk_fake")
            app.text_input(key="input_Groq").set_value("gsk_fake")
            click("Check & connect")
            self.assertEqual(len(app.success), 2)
            self.assertTrue(app.toggle(key="use_cloud").value)
            self.assertTrue(app.toggle(key="use_groq").value)
            click("My Wi-Fi keeps dropping")
            click("That worked")
            self.assertEqual(http.call_count, 5)
            self.assertTrue(http.call_args_list[0].args[1].endswith("/recall-demo-maya/config"))
            self.assertTrue(http.call_args_list[1].args[1].endswith("/models"))
            self.assertEqual(http.call_args_list[3].kwargs["json"]["model"], "openai/gpt-oss-120b")
            for call in http.call_args_list:
                url = call.args[1]
                self.assertTrue(url.startswith(("https://api.hindsight.ai/", "https://api.groq.com/")))
                key = "gsk_fake" if url.startswith("https://api.groq.com/") else "hsk_fake"
                self.assertEqual(call.kwargs["headers"]["Authorization"], f"Bearer {key}")
            click("Clear session keys")
            self.assertNotIn("key_Hindsight", app.session_state)
            self.assertNotIn("key_Groq", app.session_state)
            self.assertFalse(app.toggle(key="use_cloud").value)

    @patch("services.request_json")
    def test_live_check_requires_exact_cloud_record(self, api):
        with patch.dict(os.environ, RECALL_DB=str(self.path)):
            app = AppTest.from_file("app.py", default_timeout=25).run()
            app.text_input(key="input_Hindsight").set_value("hsk_fake")
            api.side_effect = [{"bank_id": "recall-demo-maya"}, {"success": True}, {"results": []}]
            next(b for b in app.button if b.label == "Check & connect").click().run()
            app.button(key="verify_live_memory").click().run()
            self.assertFalse(app.exception)
            self.assertIn("No exact match", app.warning[0].value)
            item = api.call_args_list[1].args[2]["items"][0]
            self.assertEqual(api.call_args.args[2]["tags"], item["tags"])
            meta = item["metadata"]
            api.side_effect = [
                {"results": [{"metadata": dict(meta, topic="another-check")}]},
                {"results": [{"metadata": meta}]},
            ]
            app.button(key="retry_live_memory").click().run()
            self.assertIn("No exact match", app.warning[0].value)
            app.button(key="retry_live_memory").click().run()
            self.assertFalse(app.exception)
            self.assertTrue(any("saved and retrieved" in s.value for s in app.success))
            self.assertEqual(api.call_count, 5)
            self.assertTrue(all(call.args[0].endswith("/memories/recall")
                                for call in api.call_args_list[2:]))
            self.assertEqual(self.db.events(), [])

    @patch("services.request_json")
    def test_new_bank_and_restricted_bank(self, api):
        api.side_effect = [services.ServiceError("not found", 404), {"banks": []}]
        self.assertIn("pending first save", services.verify_key("Hindsight", "hsk_fake", "priya"))
        api.reset_mock()
        api.side_effect = services.ServiceError("access denied", 403)
        with self.assertRaisesRegex(services.ServiceError, "recall-demo-priya"):
            services.verify_key("Hindsight", "hsk_fake", "priya")
        self.assertEqual(api.call_count, 1)

    @patch("services.request_json")
    def test_unavailable_model(self, api):
        api.return_value = {"data": [{"id": "openai/gpt-oss-20b", "active": False},
                                     {"id": "whisper-large-v3"}]}
        with self.assertRaisesRegex(services.ServiceError, "no supported chat model"):
            services.verify_key("Groq", "gsk_fake")

    @patch("services.requests.request")
    def test_invalid_credentials(self, http):
        with self.assertRaises(services.ServiceError):
            services.verify_key("Hindsight", "gsk_fake")
        http.assert_not_called()
        http.return_value.status_code = 401
        with self.assertRaisesRegex(services.ServiceError, "401") as caught:
            services.verify_key("Groq", "gsk_fake")
        self.assertNotIn("gsk_fake", str(caught.exception))

    @patch("services.request_json")
    def test_first_lookup_and_recovery(self, api):
        api.side_effect = [services.ServiceError("missing", 404), {"success": True}]
        first = agent.answer("app crashes", "maya", self.db, cloud=True)
        self.assertIn("before the first save", first.memory_note)
        self.assertNotEqual(first.source, "Hindsight")
        agent.remember(self.db, "maya", first, True, cloud=True)
        meta = api.call_args.args[2]["items"][0]["metadata"]
        api.side_effect = [{"results": [{"text": "App reopened", "metadata": meta}]}]
        again = agent.answer("same problem again", "maya", self.db, cloud=True)
        self.assertEqual(again.source, "Hindsight")
        self.assertEqual(again.action, first.action)
        self.assertFalse(again.memory_note)

    def test_typed_feedback(self):
        with patch.dict(os.environ, RECALL_DB=str(self.path)):
            app = AppTest.from_file("app.py", default_timeout=25).run()
            for message in ["My internet is slow", "That didn't work", "It worked!"]:
                app.chat_input[0].set_value(message).run()
                self.assertFalse(app.exception)
            self.assertEqual([r["worked"] for r in self.db.recent("maya")], [1, 0])

    def test_streamlit_walkthrough(self):
        def click(label):
            next(b for b in app.button if b.label == label).click().run()
            self.assertFalse(app.exception)

        with patch.dict(os.environ, RECALL_DB=str(self.path)):
            app = AppTest.from_file("app.py", default_timeout=25).run()
            click("My Wi-Fi keeps dropping")
            click("Try another fix")
            click("That worked")
            self.assertEqual([r["worked"] for r in self.db.recent("maya")], [1, 0])
            click("New chat")
            click("I’m having the same problem again")
            reply = app.session_state["turns"][-1]["reply"]
            self.assertIn("last time", reply.message)
            self.assertIn("closer", reply.action)
            app.selectbox[0].select("Arjun Shah").run()
            self.assertFalse(app.session_state["turns"])
            app.chat_input[0].set_value("Same problem again").run()
            self.assertIsNone(app.session_state["turns"][-1]["reply"].topic)
            app.toggle(key="memory").set_value(False).run()
            click("My payment failed")
            click("That worked")
            self.assertFalse(self.db.recent("arjun"))


if __name__ == "__main__":
    unittest.main()
