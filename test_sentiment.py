"""Small, fully offline checks for message sentiment and chat behavior."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import sentiment
from memory import History


class SentimentTest(unittest.TestCase):
    def test_labels_and_evidence(self):
        for message, label in [
            ("I'm so frustrated with this app", "Negative"),
            ("Can I get an invoice?", "Neutral"),
            ("Thanks, that worked perfectly!", "Positive"),
            ("I’m not happy", "Negative"),
            ("I'm happy now", "Positive"),
        ]:
            with self.subTest(message=message):
                result = sentiment.analyze(message)
                self.assertEqual(result["label"], label)
                self.assertAlmostEqual(sum(result["scores"].values()), 1)
                self.assertTrue(result["terms"])

    def test_unclear(self):
        for message in ["", "   ", "?!", "qxyzqxyz", "Will this work?"]:
            self.assertEqual(sentiment.analyze(message)["label"], "Unclear")

    def test_separate_datasets(self):
        seen = set()
        for filename in ["support_train.csv", "support_eval.csv", "support_test.csv"]:
            texts, labels = sentiment.read_examples(filename)
            self.assertEqual(set(labels), {"Positive", "Neutral", "Negative"})
            normalized = {sentiment.normalize(s) for s in texts}
            self.assertFalse(seen & normalized)
            seen.update(normalized)

    @patch("services.request_json", side_effect=AssertionError("Unexpected API request"))
    def test_chat_and_local_practice(self, request):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite"
            with patch.dict(os.environ, RECALL_DB=str(path)):
                app = AppTest.from_file("app.py", default_timeout=25).run()
                app.text_input(key="sentiment_example").set_value("Thanks, that worked perfectly!").run()
                self.assertFalse(app.exception)
                self.assertFalse(app.session_state["turns"])
                self.assertFalse(History(path).recent("maya"))
                app.chat_input[0].set_value("I'm so frustrated with this app").run()
                self.assertFalse(app.exception)
                turn = app.session_state["turns"][-1]
                self.assertEqual(turn["sentiment"]["label"], "Negative")
                self.assertEqual(turn["reply"].topic, "App crash")
                self.assertTrue(any("sorry" in m.value for m in app.markdown))
                self.assertFalse(History(path).recent("maya"))
                app.chat_input[0].set_value("That didn't work").run()
                first, followup = app.session_state["turns"]
                self.assertEqual(first["feedback_sentiment"]["label"], "Negative")
                self.assertIsNone(followup["sentiment"])
                app.chat_input[0].set_value("It worked!").run()
                self.assertEqual(app.session_state["turns"][-1]["feedback_sentiment"]["label"], "Positive")
                self.assertEqual([r["worked"] for r in History(path).recent("maya")], [1, 0])
                app.selectbox[0].select("Priya Kumar").run()
                self.assertFalse(app.exception)
                self.assertFalse(app.session_state["turns"])
                self.assertFalse(app.text_input(key="sentiment_example").value)
                request.assert_not_called()
