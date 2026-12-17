"""Check live request limits without calling a model."""

import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from config import DEMO_OPENING, Settings, session_config
from generation import GenerationError, generate_hint
from storage import HintLimitError, Storage, StorageError


class HintLimitTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / "limits.sqlite3"
        self.store = Storage(self.path)
        self.now = datetime.fromisoformat("2026-03-29T21:59:59+00:00").timestamp()
        self.enterContext(patch.object(Storage, "_request_time", lambda store, conn: self.now))
        self.sleep = self.enterContext(patch("storage.time.sleep", side_effect=self.advance))
        self.enterContext(patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True))
        self.live = session_config("live", 6, settings=Settings(study_mode=True))

    def advance(self, seconds):
        self.now += seconds

    def seed_today(self, count):
        with self.store._connection(write=True) as db:
            db.executemany("INSERT INTO hint_api_requests VALUES (?, ?)",
                           [("earlier", self.now - 61 - 3 * i) for i in range(count)])

    def times(self):
        with self.store._connection() as db:
            return [r[0] for r in db.execute("SELECT requested_at FROM hint_api_requests ORDER BY requested_at")]

    def test_day_limit_survives_restart_and_resets_at_amsterdam_midnight(self):
        self.seed_today(499)
        self.store.reserve_hint_request("last")
        reopened = Storage(self.path)
        with self.assertRaisesRegex(HintLimitError, "midnight"):
            reopened.reserve_hint_request("other")
        with self.assertRaises(HintLimitError):
            reopened.create_session(DEMO_OPENING, None, self.live)
        with reopened._connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], 0)
        self.assertEqual(len(self.times()), 500)
        # Amsterdam is on summer time. UTC midnight is still two hours away.
        self.advance(1)
        reopened.reserve_hint_request("other")
        self.sleep.assert_not_called()
        reopened.reserve_hint_request("last")
        self.sleep.assert_called_once_with(1)
        self.assertEqual(self.times(), [self.now - 2, self.now - 1, self.now])

    def test_rolling_minute_is_shared_across_writers_and_midnight(self):
        other = Storage(self.path)

        def reserve(i):
            try:
                (other if i % 2 else self.store).reserve_hint_request(str(i))
                return True
            except HintLimitError:
                return False

        with ThreadPoolExecutor(8) as workers:
            self.assertEqual(sum(workers.map(reserve, range(40))), 30)
        self.advance(59.99)
        with self.assertRaisesRegex(HintLimitError, "minute"):
            other.reserve_hint_request("new")
        self.advance(0.01)
        other.reserve_hint_request("new")
        self.assertEqual(len(self.times()), 31)
        self.sleep.assert_not_called()

    def test_cooldown_rechecks_capacity_after_sleep(self):
        self.store.reserve_hint_request("writer")
        self.advance(0.5)

        def other_writers(seconds):
            self.advance(seconds)
            for i in range(29):
                self.store.reserve_hint_request(str(i))

        self.sleep.side_effect = other_writers
        with self.assertRaisesRegex(HintLimitError, "minute"):
            self.store.reserve_hint_request("writer")
        self.sleep.assert_called_once_with(1.5)
        self.assertEqual(len(self.times()), 30)

    def generate(self, config):
        return generate_hint(DEMO_OPENING, "sensory", [], config,
                             before_request=lambda: self.store.reserve_hint_request("writer"))

    def test_retry_uses_two_slots_and_latency_excludes_wait(self):
        answer = {"hint_type": "sensory", "hint_text": "a flash of gold"}
        with patch("generation._call_live", side_effect=[TimeoutError(), answer]) as model, \
                patch("generation.time.monotonic", side_effect=lambda: self.now):
            result = self.generate(self.live)
        self.assertEqual(model.call_count, 2)
        self.sleep.assert_called_once_with(2)
        self.assertEqual(self.times(), [self.now - 2, self.now])
        self.assertEqual(result["request_latency_seconds"], 0)

    def test_invalid_last_response_cannot_retry_over_budget(self):
        self.seed_today(499)
        with patch("generation._call_live", return_value={}) as model:
            with self.assertRaises(HintLimitError):
                self.generate(self.live)
            model.assert_called_once()
        self.assertEqual(len(self.times()), 500)

    def test_mock_and_missing_credentials_use_no_slots(self):
        with patch("generation._call_live") as model, patch.dict(os.environ, {}, clear=True):
            self.generate(session_config("mock", 6, settings=Settings()))
            with self.assertRaises(GenerationError):
                self.generate(self.live)
            model.assert_not_called()
        self.assertEqual(self.times(), [])

    def test_no_live_study_call_without_a_successful_check(self):
        with patch("generation._call_live") as model:
            with self.assertRaises(GenerationError):
                generate_hint(DEMO_OPENING, "sensory", [], self.live)
            with patch.object(self.store, "reserve_hint_request", side_effect=StorageError):
                with self.assertRaises(StorageError):
                    self.generate(self.live)
            model.assert_not_called()
