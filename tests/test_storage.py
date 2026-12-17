"""Check saved state, exports, and concurrent button requests."""

import csv
import io
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from storage import Storage


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "records.sqlite3"
        self.store = Storage(self.path)
        self.config = {
            "hint_schedule": ["sensory", "emotion", "action"],
            "generation_source": "mock", "provider": "offline",
            "model": "prepared-hints-v1", "is_demo": True,
            "generation_params": {"temperature": 0.7},
            "app_version": "test", "prompt_version": "test",
            "max_story_chars": 2000, "max_text_chars": 4000,
        }
        self.sid = self.store.create_session("The boat entered the fog.", "test-01", self.config)

    def tearDown(self):
        self.temp.cleanup()

    def test_swaps_keep_one_round_and_submit_only_human_text(self):
        first = self.store.add_hint(self.sid, 1, "a cold drop on the neck")
        second = self.store.add_hint(self.sid, 1, "the sharp smell of bitter almonds", expected_hint_id=first["hint_id"])
        third = self.store.add_hint(self.sid, 1, "a distant clatter of loose chains", expected_hint_id=second["hint_id"])
        turn = self.store.get_session(self.sid)["turns"][0]
        self.assertEqual(turn["swap_count"], 2)
        self.assertEqual(turn["story_before"], "The boat entered the fog.")
        self.assertEqual([h["display_order_in_turn"] for h in turn["hints"]], [1, 2, 3])
        self.assertEqual([h["outcome"] for h in turn["hints"]], ["replaced", "replaced", "current"])
        session = self.store.submit_turn(self.sid, 1, "The captain rattled his keys.", "adapted", third["hint_id"])
        self.assertEqual(session["turns"][0]["usage_label"], "adapted")
        self.assertEqual([h["outcome"] for h in session["turns"][0]["hints"]], ["replaced", "replaced", "adapted"])
        self.assertEqual(session["current_turn_id"], 2)
        self.assertEqual(session["turns"][1]["status"], "awaiting_hint")
        self.assertEqual(session["turns"][1]["story_before"], session["final_story"])
        self.assertEqual(session["final_story"], "The boat entered the fog.\n\nThe captain rattled his keys.")
        self.assertNotIn("almonds", session["final_story"])

    def test_empty_text_missing_label_and_missing_hint_do_not_submit(self):
        with self.assertRaises(ValueError):
            self.store.submit_turn(self.sid, 1, "Hello.", "used", None)
        hint = self.store.add_hint(self.sid, 1, "a cold drop on the neck")
        for text, label in (("  \n ", "used"), ("Hello.", None), ("Hello.", "replaced")):
            with self.assertRaises(ValueError):
                self.store.submit_turn(self.sid, 1, text, label, hint["hint_id"])
        session = self.store.get_session(self.sid)
        self.assertEqual(session["final_story"], session["initial_story"])
        self.assertEqual(session["turns"][0]["status"], "writing")
        self.assertIsNone(session["turns"][0]["usage_label"])

    def test_duplicate_submits_are_idempotent(self):
        hint = self.store.add_hint(self.sid, 1, "a cold drop on the neck")
        self.store.submit_turn(self.sid, 1, "The captain coughed.", "used", hint["hint_id"])
        self.store.submit_turn(self.sid, 1, "The captain coughed.", "used", hint["hint_id"])
        session = self.store.get_session(self.sid)
        self.assertEqual(len(session["turns"]), 2)
        self.assertEqual(session["final_story"].count("The captain coughed."), 1)

    def test_failed_or_stale_swap_preserves_original_hint(self):
        hint = self.store.add_hint(self.sid, 1, "a cold drop on the neck")
        for text, expected in (("", hint["hint_id"]), ("A   COLD DROP ON THE NECK", hint["hint_id"]),
                               ("a scent of bitter almonds", None)):
            with self.assertRaises(ValueError):
                self.store.add_hint(self.sid, 1, text, expected_hint_id=expected)
        turn = self.store.get_session(self.sid)["turns"][0]
        self.assertEqual(len(turn["hints"]), 1)
        self.assertEqual(turn["swap_count"], 0)
        self.assertEqual(turn["hints"][0]["outcome"], "current")
        self.assertIsNone(turn["hints"][0]["replaced_at"])

    def test_concurrent_swaps_and_submits_are_safe(self):
        hint = self.store.add_hint(self.sid, 1, "a cold drop on the neck")

        def swap(text):
            try:
                return Storage(self.path).add_hint(self.sid, 1, text, expected_hint_id=hint["hint_id"])
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(swap, ["the sharp scent of almonds", "a chain rattling in the fog"]))
        self.assertEqual(sum(r is not None for r in result), 1)
        current = [r for r in result if r is not None][0]

        def submit(_):
            return Storage(self.path).submit_turn(self.sid, 1, "The captain coughed.", "used", current["hint_id"])

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(submit, range(2)))
        session = self.store.get_session(self.sid)
        self.assertEqual(session["turns"][0]["swap_count"], 1)
        self.assertEqual(session["final_story"].count("The captain coughed."), 1)
        self.assertEqual(len(session["turns"]), 2)

    def test_restart_recovery_and_incomplete_records(self):
        hint = self.store.add_hint(self.sid, 1, "a cold drop on the neck")
        self.store.submit_turn(self.sid, 1, "The captain coughed.", "used", hint["hint_id"])
        next_hint = self.store.add_hint(self.sid, 2, "a sudden feeling of guilt")
        self.store.mark_incomplete(self.sid)
        restored_store = Storage(self.path)
        restored = restored_store.get_session(self.sid)
        self.assertEqual(restored["status"], "incomplete")
        self.assertEqual(restored["current_turn_id"], 2)
        self.assertEqual(restored["turns"][1]["hints"][0]["hint_id"], next_hint["hint_id"])
        exported = json.loads(restored_store.export_json(self.sid))
        self.assertEqual(exported["turns"][1]["status"], "writing")
        self.assertIsNone(exported["turns"][1]["usage_label"])
        resumed = restored_store.resume_session(self.sid)
        self.assertEqual(resumed["status"], "active")
        self.assertIsNone(resumed["ended_at"])
        self.assertIn("The captain coughed.", resumed["final_story"])

    def test_completed_session_stays_saved_when_new_session_starts(self):
        for turn_id, label in enumerate(("used", "adapted", "not_used"), 1):
            hint = self.store.add_hint(self.sid, turn_id, "a cold drop on the neck")
            session = self.store.submit_turn(self.sid, turn_id, f"The captain wrote line {turn_id}.", label, hint["hint_id"])
        self.assertEqual(session["status"], "completed")
        self.assertEqual(len(session["turns"]), 3)
        self.assertIsNotNone(session["ended_at"])
        self.store.create_session("A different story.", None, self.config)
        self.store.mark_incomplete(self.sid)
        self.assertEqual(self.store.get_session(self.sid)["status"], "completed")
        self.assertEqual(len(self.store.list_sessions()), 2)
        for turn in session["turns"]:
            self.assertGreaterEqual(turn["turn_elapsed_seconds"], 0)
            self.assertTrue(turn["submitted_at"].endswith("+00:00"))

    def test_existing_questionnaires_keep_their_original_meanings(self):
        # Set up a demo created before the optional feedback field was added.
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DROP TABLE questionnaires")
            conn.execute("""
                CREATE TABLE questionnaires (
                    session_id TEXT PRIMARY KEY, sensory_influence INTEGER,
                    emotion_influence INTEGER, action_influence INTEGER, submitted_at TEXT
                )
            """)
            conn.execute("INSERT INTO questionnaires VALUES (?, 1, 2, 4, 'old')", (self.sid,))
        restored = Storage(self.path)
        legacy = restored.get_questionnaire(self.sid)
        self.assertEqual(legacy["sensory_influence"], 1)
        self.assertEqual(legacy["open_question"], "")
        self.assertNotIn("inspiration", legacy)
        self.assertEqual(self.snapshot_csv(restored, self.sid)["questionnaire_version"], "legacy-unversioned")
        sid = restored.create_session("A fox visits.", None, self.config)
        for i in range(1, 4):
            hint = restored.add_hint(sid, i, "a soft orange glow")
            restored.submit_turn(sid, i, "The fox watches.", "used", hint["hint_id"])
        answers = {"inspiration": 5, "agency": 3, "ownership": 4}
        restored.save_questionnaire(sid, answers)
        restored.save_questionnaire(sid, {**answers, "agency": 1})
        reopened = Storage(self.path)
        self.assertEqual(reopened.get_questionnaire(self.sid), legacy)
        self.assertEqual(self.snapshot_csv(reopened, sid)["agency"], "3")
        self.assertEqual(json.loads(reopened.export_json(sid))["questionnaire"]["ownership"], 4)

    @staticmethod
    def snapshot_csv(store, sid):
        return next(csv.DictReader(io.StringIO(store.export_csv(sid, "questionnaire"))))

    def test_json_and_csv_preserve_chinese_quotes_commas_and_newlines(self):
        hint = self.store.add_hint(self.sid, 1, "a cold drop on the neck")
        text = '船长说："Hello, fog."\nThen the boat stopped.'
        self.store.submit_turn(self.sid, 1, text, "adapted", hint["hint_id"])
        parsed = json.loads(self.store.export_json(self.sid))
        turns = list(csv.DictReader(io.StringIO(self.store.export_csv(self.sid, "turns"))))
        hints = list(csv.DictReader(io.StringIO(self.store.export_csv(self.sid, "hints"))))
        self.assertEqual(parsed["turns"][0]["user_text"], text)
        self.assertEqual(turns[0]["user_text"], text)
        self.assertEqual(len(turns), 2)
        self.assertEqual(turns[1]["usage_label"], "")
        self.assertEqual(len(hints), 1)
        self.assertEqual(hints[0]["outcome"], "adapted")
        self.assertEqual(hints[0]["generation_source"], "mock")
        self.assertEqual(hints[0]["is_demo"], "True")

    def test_metrics_use_completed_rounds_and_keep_empty_types_na(self):
        self.config["hint_schedule"] = ["sensory"] * 3
        sid = self.store.create_session("The boat entered the fog.", None, self.config)
        for turn_id, label in enumerate(("used", "adapted", "not_used"), 1):
            hint = self.store.add_hint(sid, turn_id, "a cold drop on the neck")
            if turn_id == 1:
                for text in ("a scent of bitter almonds", "a chain rattling in the fog"):
                    hint = self.store.add_hint(sid, turn_id, text, expected_hint_id=hint["hint_id"])
            self.store.submit_turn(sid, turn_id, "The boat moved forward.", label, hint["hint_id"])
        sensory, emotion, action = self.store.metrics(sid)
        self.assertEqual(sensory["completed_turns"], 3)
        self.assertEqual(sensory["final_hint_uptake_rate"], 2 / 3)
        self.assertEqual(sensory["mean_swaps_per_turn"], 2 / 3)
        self.assertEqual(sensory["adaptation_rate"], 1 / 3)
        self.assertEqual(sensory["nonuse_rate"], 1 / 3)
        for empty in (emotion, action):
            self.assertEqual(empty["completed_turns"], 0)
            self.assertIsNone(empty["final_hint_uptake_rate"])

    def test_secrets_are_never_saved_or_exported(self):
        self.config.update({"api_key": "secret-marker", "endpoint": "https://user:secret-marker@example.com/v1?api_key=secret-marker"})
        self.config["generation_params"]["api_key"] = "secret-marker"
        sid = self.store.create_session("A boat.", None, self.config)
        exported = self.store.export_json(sid)
        self.assertNotIn("secret-marker", exported)
        self.assertEqual(json.loads(exported)["config"]["endpoint"], "https://example.com/v1")

    def test_locked_schedule_and_validation(self):
        self.config["hint_schedule"].reverse()
        saved = self.store.get_session(self.sid)
        self.assertEqual(saved["hint_schedule"], ["sensory", "emotion", "action"])
        self.assertEqual(saved["turns"][0]["assigned_hint_type"], "sensory")
        with self.assertRaises(ValueError):
            self.store.create_session(" \n", None, self.config)
        with self.assertRaises(KeyError):
            self.store.get_session("missing")


if __name__ == "__main__":
    unittest.main()
