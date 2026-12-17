"""Check the writing flow through the actual Streamlit app."""

from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from generation import GenerationError, generate_hint
from storage import Storage

ROOT = Path(__file__).resolve().parents[1]
OPENING = "The fishing boat slid into a bay thick with fog."


class AppFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="cocreative-ui-test-")
        self.environment = patch.dict(
            os.environ,
            {
                "COCREATIVE_MODE": "demo",
                "DATABASE_URL": "",
                "COCREATIVE_DATA_DIR": self.temp.name,
                "COCREATIVE_DEFAULT_SOURCE": "mock",
                "COCREATIVE_HINT_ORDER": "sensory,emotion,action",
            },
        )
        self.environment.start()
        self.app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=45)
        self.app.run()
        self.assert_no_errors()

    def tearDown(self):
        self.environment.stop()
        self.temp.cleanup()

    def assert_no_errors(self):
        self.assertEqual(list(self.app.exception), [])

    def click(self, key):
        self.app.button(key=key).click().run()
        self.assert_no_errors()

    def start(self):
        self.app.selectbox(key="source").set_value("mock")
        self.app.text_area(key="opening").input(OPENING).run()
        self.click("start")
        self.sid = self.app.session_state["session_id"]
        self.store = Storage(Path(self.temp.name) / "stories.sqlite3")
        return self.store.get_session(self.sid)

    def snapshot(self):
        return self.store.get_session(self.sid)

    def write(self, text, label=None):
        self.app.text_area(key="draft").input(text)
        if label:
            self.app.radio(key="usage").set_value(label)
        self.app.run()
        self.assert_no_errors()

    def test_complete_swap_rate_export_and_resume(self):
        with patch("generation.generate_hint", wraps=generate_hint) as model:
            session = self.start()
            self.assertEqual(session["generation_source"], "mock")
            self.assertTrue(session["is_demo"])
            self.assertEqual(len(session["turns"][0]["hints"]), 1)
            first_call_count = model.call_count
            self.app.run()
            self.assertEqual(model.call_count, first_call_count)

            draft = 'The captain said, "雾很冷," and gripped the rail.\nA bell rang.'
            self.write(draft, "used")
            for _ in range(2):
                self.click("swap")
                self.assertEqual(self.app.text_area(key="draft").value, draft)
                self.assertIsNone(self.app.radio(key="usage").value)
            session = self.snapshot()
            turn = session["turns"][0]
            self.assertEqual(len(session["turns"]), 1)
            self.assertEqual(turn["swap_count"], 2)
            self.assertEqual(turn["story_before"], OPENING)
            self.assertEqual(turn["assigned_hint_type"], "sensory")
            self.assertEqual(
                [hint["outcome"] for hint in turn["hints"]],
                ["replaced", "replaced", "current"],
            )

            if not self.app.button(key="submit").disabled:
                self.click("submit")
            self.assertEqual(self.snapshot()["turns"][0]["status"], "writing")
            self.write(draft, "adapted")
            self.click("submit")
            first_turn = self.snapshot()["turns"][0]
            self.assertEqual(first_turn["usage_label"], "adapted")
            self.assertEqual(first_turn["hints"][-1]["outcome"], "adapted")
            self.assertEqual(first_turn["user_text"], draft)
            self.assertIn(draft, model.call_args.args[0])
            self.assertEqual(self.app.text_area(key="draft").value, "")
            self.assertIsNone(self.app.radio(key="usage").value)

            for text, label in [
                ('He whispered, "I remember this place," as guilt rose in his chest.', "used"),
                ("He waited quietly for the fog to clear.", "not_used"),
            ]:
                self.write(text, label)
                self.click("submit")

            session = self.snapshot()
            self.assertEqual(session["status"], "completed")
            self.assertEqual(
                [turn["usage_label"] for turn in session["turns"]],
                ["adapted", "used", "not_used"],
            )
            self.assertEqual(session["final_story"].count(draft), 1)
            call_count = model.call_count
            self.app.run()
            self.assertEqual(model.call_count, call_count)
            exported = json.loads(self.store.export_json(self.sid))
            self.assertEqual(exported["session_id"], self.sid)
            self.assertEqual(exported["final_story"], session["final_story"])
            turns = list(csv.DictReader(io.StringIO(self.store.export_csv(self.sid, "turns"))))
            hints = list(csv.DictReader(io.StringIO(self.store.export_csv(self.sid, "hints"))))
            self.assertEqual(len(turns), 3)
            self.assertEqual(len(hints), 5)
            self.assertEqual(turns[0]["user_text"], draft)
            self.assertEqual([row["outcome"] for row in hints[:3]], ["replaced", "replaced", "adapted"])

            restored = AppTest.from_file(str(ROOT / "app.py"), default_timeout=45)
            restored.query_params["session"] = self.sid
            restored.run()
            self.assertEqual(list(restored.exception), [])
            self.assertEqual(restored.session_state["session_id"], self.sid)
            self.assertEqual(model.call_count, call_count)

    def test_failed_swap_keeps_hint_and_draft_then_retries(self):
        self.start()
        draft = "A shadow moved below the boat."
        self.write(draft, "adapted")
        before = self.snapshot()
        with patch("generation.generate_hint", side_effect=GenerationError("Test service unavailable.")):
            self.click("swap")
        after = self.snapshot()
        self.assertEqual(after["turns"], before["turns"])
        self.assertEqual(self.app.text_area(key="draft").value, draft)
        self.assertEqual(self.app.radio(key="usage").value, "adapted")
        self.click("retry")
        self.assertEqual(self.snapshot()["turns"][0]["swap_count"], 1)
        self.assertEqual(self.app.text_area(key="draft").value, draft)
        self.assertIsNone(self.app.radio(key="usage").value)

    def test_next_hint_failure_keeps_submission_and_can_resume(self):
        self.start()
        draft = "A gull called from somewhere beyond the fog."
        self.write(draft, "not_used")
        with patch("generation.generate_hint", side_effect=GenerationError("Test service unavailable.")):
            self.click("submit")
        session = self.snapshot()
        self.assertEqual(session["turns"][0]["status"], "completed")
        self.assertEqual(session["turns"][1]["status"], "awaiting_hint")
        self.assertEqual(session["final_story"].count(draft), 1)
        self.assertEqual(session["turns"][1]["hints"], [])
        with patch("generation.generate_hint", wraps=generate_hint) as model:
            self.click("retry")
            self.assertIn(draft, model.call_args.args[0])
        self.assertEqual(self.snapshot()["turns"][1]["status"], "writing")
        self.click("new")
        self.assertEqual(self.store.get_session(self.sid)["status"], "incomplete")
        unfinished = list(csv.DictReader(io.StringIO(self.store.export_csv(self.sid, "turns"))))
        self.assertEqual(unfinished[1]["usage_label"], "")
        with patch("generation.generate_hint", wraps=generate_hint) as model:
            self.app.text_input(key="resume_id").input(self.sid).run()
            self.click("resume")
            self.assertEqual(model.call_count, 0)
        self.assertEqual(self.snapshot()["status"], "active")
        self.assertEqual(self.snapshot()["final_story"].count(draft), 1)

    def test_blank_body_never_completes_turn(self):
        self.start()
        self.write("   ", "used")
        if not self.app.button(key="submit").disabled:
            self.click("submit")
        self.assertEqual(self.snapshot()["turns"][0]["status"], "writing")
        self.assertIsNone(self.snapshot()["turns"][0]["usage_label"])

    def test_six_round_custom_order_and_ordinary_controls_keep_draft(self):
        order = ["action", "sensory", "emotion"]
        with patch.dict(os.environ, {"COCREATIVE_HINT_ORDER": ",".join(order)}), patch("generation.generate_hint", wraps=generate_hint) as model:
            self.app.selectbox(key="turn_count").set_value(6).run()
            session = self.start()
            self.assertEqual(session["hint_schedule"], order * 2)
            self.assertEqual(session["planned_turn_count"], 6)
            draft = 'The captain said, "Stay close," and lifted the lantern.'
            self.write(draft, "adapted")
            calls_before = model.call_count
            self.app.checkbox(key="show_category").set_value(True).run()
            self.assert_no_errors()
            self.assertEqual(self.app.text_area(key="draft").value, draft)
            self.assertEqual(self.app.radio(key="usage").value, "adapted")
            for filename in ("session.json", "turns.csv", "hints.csv"):
                self.app.download_button(key=f"download_{filename}").click().run()
                self.assert_no_errors()
                self.assertEqual(self.app.text_area(key="draft").value, draft)
                self.assertEqual(self.app.radio(key="usage").value, "adapted")
            self.assertEqual(model.call_count, calls_before)
            self.assertEqual(len(self.snapshot()["turns"][0]["hints"]), 1)
            self.click("submit")
            for turn_id in range(2, 7):
                self.write(f"The captain counted {turn_id} lights beyond the boat.", "not_used")
                self.click("submit")
            session = self.snapshot()
            self.assertEqual(session["status"], "completed")
            self.assertEqual([turn["assigned_hint_type"] for turn in session["turns"]], order * 2)
            self.assertEqual(len(session["turns"]), 6)
            self.assertEqual(model.call_count, 6)
            self.assertTrue(all(turn["status"] == "completed" for turn in session["turns"]))
            self.assertTrue(all(len(turn["hints"]) == 1 for turn in session["turns"]))
            self.assertEqual({row["hint_type"]: row["completed_turns"] for row in self.store.metrics(self.sid)}, {hint_type: 2 for hint_type in order})

    def test_missing_live_key_requires_explicit_mock_session(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": "", "LLM_API_KEY": "", "OPENAI_API_KEY": ""}), patch("generation.request.urlopen") as transport:
            self.app.selectbox(key="source").set_value("live")
            self.app.text_area(key="opening").input(OPENING).run()
            self.click("start")
            self.sid = self.app.session_state["session_id"]
            self.store = Storage(Path(self.temp.name) / "stories.sqlite3")
            live_sid = self.sid
            session = self.snapshot()
            self.assertEqual(session["generation_source"], "live")
            self.assertEqual(session["current_turn_id"], 1)
            self.assertEqual(session["turns"][0]["status"], "awaiting_hint")
            self.assertEqual(session["turns"][0]["hints"], [])
            self.assertEqual(session["final_story"], OPENING)
            self.assertIn("not configured", self.app.session_state["generation_error"])
            self.assertTrue(self.app.button(key="submit").disabled)
            self.click("retry")
            retried = self.snapshot()
            self.assertEqual(retried["generation_source"], "live")
            self.assertEqual(retried["current_turn_id"], 1)
            self.assertEqual(retried["turns"][0]["hints"], [])
            self.assertEqual(retried["turns"][0]["status"], "awaiting_hint")
            transport.assert_not_called()
            self.click("new")
            self.assertEqual(self.store.get_session(live_sid)["status"], "incomplete")
            mock_session = self.start()
            self.assertNotEqual(mock_session["session_id"], live_sid)
            self.assertEqual(mock_session["generation_source"], "mock")
            self.assertTrue(mock_session["is_demo"])
            self.assertEqual(mock_session["turns"][0]["status"], "writing")
            self.assertEqual(len(mock_session["turns"][0]["hints"]), 1)
            self.assertTrue(any("Offline demo" in item.value for item in self.app.markdown))
            transport.assert_not_called()

    def test_gemini_native_protocol_swap_submit_and_export(self):
        calls = []
        secret = "test-gemini-flow-secret"
        model = "gemini-live-flow-test"
        endpoint = f"https://example.test/gemini/models/{model}:generateContent"
        first_hint = "a sharp smell of bitter almonds"
        second_hint = "a thin stripe of pale light"
        draft = "The lantern painted a narrow ribbon across the water."

        class FakeResponse:
            def __init__(self, hint_type, hint_text):
                self.hint_type = hint_type
                self.hint_text = hint_text

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit):
                content = json.dumps({"hint_type": self.hint_type, "hint_text": self.hint_text})
                return json.dumps({"candidates": [{
                    "finishReason": "STOP",
                    "content": {"role": "model", "parts": [{"text": content}]},
                }]}).encode()

        def fake_transport(request, timeout):
            payload = json.loads(request.data)
            user = json.loads(payload["contents"][0]["parts"][0]["text"])
            self.assertEqual(request.full_url, endpoint)
            self.assertEqual(request.get_header("X-goog-api-key"), secret)
            self.assertIsNone(request.get_header("Authorization"))
            self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")
            self.assertIn("NOT events in the story", payload["systemInstruction"]["parts"][0]["text"])
            calls.append(user)
            hint_type = user["requested_hint_type"]
            if hint_type == "sensory":
                text = second_hint if user["previous_hints_not_story_facts"] else first_hint
            else:
                self.assertEqual(hint_type, "emotion")
                text = "a sudden feeling of guilt"
            return FakeResponse(hint_type, text)

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "gemini", "LLM_MODEL": model,
            "LLM_ENDPOINT": "https://example.test/gemini/models/{model}:generateContent",
            "GEMINI_API_KEY": secret, "GOOGLE_API_KEY": "", "LLM_API_KEY": "",
        }), patch("generation.request.urlopen", side_effect=fake_transport) as transport:
            self.app.selectbox(key="source").set_value("live")
            self.app.text_area(key="opening").input(OPENING).run()
            self.click("start")
            self.sid = self.app.session_state["session_id"]
            self.store = Storage(Path(self.temp.name) / "stories.sqlite3")
            self.assertEqual(self.snapshot()["turns"][0]["hints"][0]["hint_text"], first_hint)
            self.write(draft, "used")
            os.environ["LLM_MODEL"] = "gemini-new-session-only"
            self.click("swap")
            self.assertEqual(self.app.text_area(key="draft").value, draft)
            self.assertIsNone(self.app.radio(key="usage").value)
            self.assertEqual(self.snapshot()["turns"][0]["hints"][-1]["hint_text"], second_hint)
            self.write(draft, "adapted")
            self.click("submit")

            session = self.snapshot()
            self.assertEqual(session["provider"], "gemini")
            self.assertEqual(session["generation_source"], "live")
            self.assertEqual(session["model"], model)
            self.assertEqual(session["config"]["endpoint"], endpoint)
            self.assertTrue(session["is_demo"])
            self.assertEqual(session["current_turn_id"], 2)
            first_turn, next_turn = session["turns"]
            self.assertEqual(first_turn["status"], "completed")
            self.assertEqual(first_turn["usage_label"], "adapted")
            self.assertEqual(first_turn["user_text"], draft)
            self.assertEqual(first_turn["swap_count"], 1)
            self.assertEqual([h["outcome"] for h in first_turn["hints"]], ["replaced", "adapted"])
            self.assertEqual(next_turn["status"], "writing")
            self.assertEqual(next_turn["assigned_hint_type"], "emotion")
            self.assertEqual(next_turn["story_before"], first_turn["story_after"])
            self.assertEqual(len(next_turn["hints"]), 1)
            self.assertEqual(transport.call_count, 3)
            self.assertEqual(calls[0]["committed_story"], OPENING)
            self.assertEqual(calls[1]["committed_story"], OPENING)
            self.assertEqual(calls[1]["previous_hints_not_story_facts"], [first_hint])
            self.assertEqual(calls[2]["committed_story"], OPENING + "\n\n" + draft)
            self.assertNotIn(first_hint, calls[2]["committed_story"])
            self.assertNotIn(second_hint, calls[2]["committed_story"])
            self.assertEqual(calls[2]["previous_hints_not_story_facts"], [])
            for content in (
                self.store.export_json(self.sid), self.store.export_csv(self.sid, "turns"),
                self.store.export_csv(self.sid, "hints"),
            ):
                self.assertNotIn(secret, content)


if __name__ == "__main__":
    unittest.main()
