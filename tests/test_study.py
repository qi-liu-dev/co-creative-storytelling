"""Use a disposable local PostgreSQL database for the optional study tests."""

import csv
import io
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from streamlit.testing.v1 import AppTest

from config import get_settings, session_config


APP = str(Path(__file__).resolve().parents[1] / "app.py")
OPENING = "The baker found a letter in the flour bin."
TEST_URL = os.environ.get("COCREATIVE_TEST_DATABASE_URL", "")


def local_test_database():
    url = urlsplit(TEST_URL)
    return (
        url.scheme in {"postgres", "postgresql"}
        and url.hostname in {"localhost", "127.0.0.1", "::1"}
        and not {"host", "hostaddr", "service"}.intersection(parse_qs(url.query))
    )


class StudyConfigurationTests(unittest.TestCase):
    def test_missing_database_does_not_fall_back_to_local_storage(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "COCREATIVE_MODE": "study", "COCREATIVE_DEFAULT_SOURCE": "mock",
            "COCREATIVE_DATA_DIR": folder, "DATABASE_URL": "",
        }), patch("config.load_local_env"):
            app = AppTest.from_file(APP).run()
            self.assertFalse(app.exception)
            self.assertTrue(app.error)
            self.assertFalse(app.text_area)
            self.assertFalse((Path(folder) / "stories.sqlite3").exists())


@unittest.skipUnless(local_test_database(), "Set COCREATIVE_TEST_DATABASE_URL to a local test database.")
class StudyTests(unittest.TestCase):
    def setUp(self):
        from postgres_storage import study_store

        self.enterContext(patch("config.load_local_env"))
        self.enterContext(patch.dict(os.environ, {
            "COCREATIVE_MODE": "study", "DATABASE_URL": TEST_URL,
            "COCREATIVE_DEFAULT_SOURCE": "mock", "LLM_PROVIDER": "gemini",
            "COCREATIVE_HINT_ORDER": "sensory,emotion,action",
            "GEMINI_API_KEY": "test-key-not-for-network-use",
        }, clear=True))
        self.enterContext(patch("generation.request.urlopen", side_effect=AssertionError("Unexpected API call")))
        self.store = study_store(TEST_URL)

    def start(self):
        self.app = AppTest.from_file(APP, default_timeout=30).run()
        self.assertFalse(self.app.exception)
        self.assertFalse(self.app.error)
        self.assertFalse(self.app.text_input)
        self.assertFalse(self.app.selectbox)
        self.assertFalse(self.app.checkbox)
        self.app.text_area(key="opening").input("  ")
        self.app.button(key="start").click().run()
        self.assertTrue(self.app.warning)
        self.assertIsNone(self.app.session_state["session_id"])
        self.app.text_area(key="opening").input(OPENING)
        self.app.button(key="start").click().run()
        self.assertFalse(self.app.exception)
        self.assertFalse(self.app.download_button)
        self.assertNotIn("session", self.app.query_params)
        self.sid = self.app.session_state["session_id"]
        session = self.store.get_session(self.sid)
        self.assertTrue(session["participant_code"])
        self.assertEqual(session["initial_story"], OPENING)
        self.assertIsNone(session.get("consented_at"))
        self.assertIsNone(session.get("consent_version"))
        return session

    def test_preview_swaps_six_rounds_and_questionnaire(self):
        import psycopg

        session = self.start()
        self.assertTrue(session["is_demo"])
        self.assertEqual(session["generation_source"], "mock")
        self.assertEqual(session["planned_turn_count"], 6)
        self.app.text_area(key="draft").input("She looked inside.")
        self.app.radio(key="usage").set_value("used").run()
        self.app.button(key="swap").click().run()
        self.assertEqual(self.app.text_area(key="draft").value, "She looked inside.")
        self.assertIsNone(self.app.radio(key="usage").value)

        labels = ["adapted", "used", "not_used"] * 2
        for number, label in enumerate(labels, 1):
            self.app.text_area(key="draft").input(f"She read line {number}.")
            self.app.radio(key="usage").set_value(label).run()
            self.app.button(key="submit").click().run()
            self.assertFalse(self.app.exception)
        session = self.store.get_session(self.sid)
        self.assertEqual(session["status"], "completed")
        self.assertEqual([turn["usage_label"] for turn in session["turns"]], labels)
        self.assertEqual([h["outcome"] for h in session["turns"][0]["hints"]], ["replaced", "adapted"])
        self.assertTrue(session["final_story"].endswith("She read line 6."))
        self.assertEqual(len(self.app.radio), 3)
        self.assertEqual(len(self.app.text_area), 1)

        def submit_questionnaire():
            next(b for b in self.app.button if b.label == "Submit questionnaire").click().run()
            self.assertFalse(self.app.exception)

        submit_questionnaire()
        self.assertTrue(self.app.error)
        self.assertIsNone(self.store.get_questionnaire(self.sid))
        for radio, rating in zip(self.app.radio, [3, 5, 2]):
            radio.set_value(rating)
        feedback = 'The hint felt "right", then surprising.\n谢谢！'
        self.app.text_area[0].input(feedback)
        submit_questionnaire()
        self.assertFalse(self.app.radio)
        self.assertFalse(self.app.download_button)
        with psycopg.connect(TEST_URL) as conn:
            row = conn.execute(
                "SELECT inspiration, agency, ownership, open_question, questionnaire_version "
                "FROM story_study.questionnaires WHERE session_id=%s", (self.sid,)
            ).fetchone()
        self.assertEqual(row[:4], (3, 5, 2, feedback))
        self.assertTrue(row[4])

    def test_live_session_is_private_even_if_someone_knows_its_id(self):
        os.environ["COCREATIVE_DEFAULT_SOURCE"] = "live"
        result = {"hint_type": "sensory", "hint_text": "a faint scent of mint"}
        with patch("generation._call_live", return_value=result) as api:
            session = self.start()
            self.assertFalse(session["is_demo"])
            self.assertEqual(session["turns"][0]["hints"][0]["hint_text"], result["hint_text"])
            other = AppTest.from_file(APP, default_timeout=30)
            other.query_params["session"] = self.sid
            other.run()
            self.assertFalse(other.exception)
            self.assertIsNone(other.session_state["session_id"])
            self.assertFalse(other.text_input)
            self.assertFalse(other.download_button)
            self.assertNotIn(OPENING, "".join(m.value for m in other.markdown))
            api.assert_called_once()

    def test_live_limit_preserves_swap_and_retry_after_submit(self):
        from storage import HintLimitError

        os.environ["COCREATIVE_DEFAULT_SOURCE"] = "live"
        answers = [
            {"hint_type": "sensory", "hint_text": "a faint scent of mint"},
            {"hint_type": "emotion", "hint_text": "a sudden wave of relief"},
        ]
        draft = "She smelled mint on the envelope."
        message = "Please wait a minute and try again."
        with patch("generation._call_live", side_effect=answers) as api:
            before = self.start()
            self.app.text_area(key="draft").input(draft)
            self.app.radio(key="usage").set_value("used").run()
            with patch.object(self.store, "reserve_hint_request", side_effect=HintLimitError(message)):
                self.app.button(key="swap").click().run()
                self.assertFalse(self.app.exception)
                self.assertIn(message, self.app.error[0].value)
                self.assertEqual(self.app.text_area(key="draft").value, draft)
                self.assertEqual(self.app.radio(key="usage").value, "used")
                self.assertEqual(self.store.get_session(self.sid)["turns"], before["turns"])
                self.assertFalse(self.app.button(key="submit").disabled)

                self.app.button(key="submit").click().run()
                self.assertFalse(self.app.exception)
                self.assertIn(message, self.app.error[0].value)
                first, second = self.store.get_session(self.sid)["turns"]
                self.assertEqual(first["user_text"], draft)
                self.assertEqual(first["swap_count"], 0)
                self.assertEqual(second["status"], "awaiting_hint")
                self.assertEqual(second["hints"], [])
                api.assert_called_once()

            self.app.button(key="retry").click().run()
            self.assertFalse(self.app.exception)
            self.assertFalse(self.app.error)
            session = self.store.get_session(self.sid)
            self.assertEqual(session["final_story"], OPENING + "\n\n" + draft)
            self.assertEqual(session["turns"][1]["status"], "writing")
            self.assertEqual(session["turns"][1]["hints"][0]["hint_text"], answers[1]["hint_text"])
            self.assertEqual(api.call_count, 2)

    def test_concurrent_requests_only_replace_and_submit_once(self):
        config = session_config("mock", 6, settings=get_settings())
        sid = self.store.create_session(OPENING, None, config)
        first = self.store.add_hint(sid, 1, "a drop of cold water")

        def swap(text):
            try:
                return self.store.add_hint(sid, 1, text, expected_hint_id=first["hint_id"])
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            swaps = list(pool.map(swap, ["a sharp crack", "a familiar scent of butter"]))
            current, = [h for h in swaps if h]
            jobs = [pool.submit(self.store.submit_turn, sid, 1, "She laughed.", "used", current["hint_id"])
                    for _ in range(2)]
            for job in jobs:
                job.result()
        session = self.store.get_session(sid)
        self.assertEqual(len(session["turns"]), 2)
        self.assertEqual(session["turns"][0]["swap_count"], 1)
        self.assertEqual(session["final_story"].count("She laughed."), 1)

    def test_dashboard_exports_link_study_rows_and_exclude_mock(self):
        import psycopg

        mock = session_config("mock", 6, settings=get_settings())
        os.environ["COCREATIVE_DEFAULT_SOURCE"] = "live"
        live = session_config("live", 6, settings=get_settings())
        story = 'A baker said, "Hello!"\nThe ovens answered.'
        feedback = 'The hints felt "new", and useful.\n谢谢！'
        ids = []
        for config in (mock, live):
            sid = self.store.create_session(story, None, config)
            ids.append(sid)
            for i in range(1, 7):
                hint = self.store.add_hint(sid, i, "a warm beam of sunlight")
                if i == 1:
                    hint = self.store.add_hint(sid, i, "the aroma of warm bread",
                                               expected_hint_id=hint["hint_id"])
                self.store.submit_turn(sid, i, f"Line {i}.", "used", hint["hint_id"])
            self.store.save_questionnaire(sid, {
                "inspiration": 4, "agency": 3, "ownership": 5, "open_question": feedback,
            })

        queries = (Path(APP).parent / "scripts" / "export_study.sql").read_text().split(";")
        exported = []
        with psycopg.connect(TEST_URL) as conn, conn.cursor() as cur:
            for query in filter(str.strip, queries):
                with cur.copy(f"COPY ({query}) TO STDOUT WITH CSV HEADER") as data:
                    raw = b"".join(data).decode("utf-8")
                rows = list(csv.DictReader(io.StringIO(raw)))
                self.assertNotIn(ids[0], {row["session_id"] for row in rows})
                exported.append([row for row in rows if row["session_id"] == ids[1]])
        self.assertEqual([len(rows) for rows in exported], [1, 6, 7, 1])
        sessions, turns, hints, answers = exported
        self.assertEqual(sessions[0]["initial_story"], story)
        self.assertEqual(sessions[0]["completed_turns"], "6")
        self.assertEqual(turns[0]["final_hint_id"], hints[1]["hint_id"])
        self.assertEqual(hints[0]["outcome"], "replaced")
        self.assertEqual(answers[0]["open_question"], feedback)

    def test_export_archive_keeps_partial_stories_and_missing_questionnaires(self):
        from scripts.export_study import export

        mock = self.store.create_session("Mock example.", None, session_config("mock", 6))
        os.environ["COCREATIVE_DEFAULT_SOURCE"] = "live"
        live = session_config("live", 6)
        partial = self.store.create_session("An unfinished tale.", None, live)
        answered, unanswered = [self.store.create_session("A letter arrived.", None, live)
                                for _ in range(2)]
        for sid in (answered, unanswered):
            for number in range(1, 7):
                hint = self.store.add_hint(sid, number, "a smudge of ink")
                self.store.submit_turn(sid, number, f"Part {number}.", "used", hint["hint_id"])
        feedback = 'The first hint, "ink".\n太好了！'
        self.store.save_questionnaire(answered, {
            "inspiration": 5, "agency": 4, "ownership": 3, "open_question": feedback,
        })

        with tempfile.TemporaryDirectory() as temp:
            target, _ = export(TEST_URL, Path(temp))
            with ZipFile(target.with_suffix(".zip")) as z:
                self.assertIsNone(z.testzip())
                def rows(filename):
                    data = z.read(filename).decode("utf-8-sig")
                    return list(csv.DictReader(io.StringIO(data)))

                stories = {r["session_id"]: r for r in rows("sessions.csv")}
                responses = {r["session_id"]: r for r in rows("questionnaires.csv")}
                self.assertNotIn(mock, stories)
                self.assertEqual(stories[partial]["completed_turns"], "0")
                self.assertEqual(stories[unanswered]["questionnaire_submitted_at"], "")
                self.assertNotIn(unanswered, responses)
                self.assertEqual(responses[answered]["open_question"], feedback)
                self.assertEqual(sum(r["session_id"] == answered for r in rows("turns.csv")), 6)
                self.assertEqual(sum(r["session_id"] == answered for r in rows("hints.csv")), 6)
                report = z.read("stories-and-answers.txt").decode()
                self.assertIn(feedback, report)
                self.assertIn(partial, report)
                self.assertIn("问卷尚未提交", report)
            everything, _ = export(TEST_URL, Path(temp), include_mock=True)
            self.assertIn(mock, (everything / "sessions.csv").read_text(encoding="utf-8-sig"))
