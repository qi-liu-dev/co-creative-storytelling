"""SQLite records for the co-creative storytelling demo."""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


HINT_TYPES = ("sensory", "emotion", "action")
USAGE_LABELS = ("used", "adapted", "not_used")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _safe_config(config):
    """Keep credentials out of the database and exports."""
    keys = (
        "hint_schedule", "generation_source", "provider", "model", "is_demo",
        "app_version", "prompt_version", "max_story_chars", "max_text_chars",
        "timeout_seconds",
    )
    saved = {key: config[key] for key in keys if key in config}
    parameter_keys = ("temperature", "top_p", "max_tokens",
                      "max_output_tokens", "max_completion_tokens", "seed")
    saved["generation_params"] = {
        key: value for key, value in config.get("generation_params", {}).items()
        if key in parameter_keys
    }
    if config.get("endpoint"):
        endpoint = urlsplit(config["endpoint"])
        host = endpoint.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        if endpoint.port:
            host += f":{endpoint.port}"
        saved["endpoint"] = urlunsplit(
            (endpoint.scheme, host, endpoint.path, "", ""))
    return saved


class Storage:
    def __init__(self, db_path):
        self.db_path = str(db_path)
        self._uri = False
        self._keeper = None
        if self.db_path == ":memory:":
            self.db_path = f"file:story-{uuid.uuid4()}?mode=memory&cache=shared"
            self._uri = True
            self._keeper = self._connect()
        else:
            Path(self.db_path).expanduser().resolve(
            ).parent.mkdir(parents=True, exist_ok=True)
            self.db_path = str(Path(self.db_path).expanduser().resolve())
        conn = self._connect()
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    participant_code TEXT,
                    is_demo INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('active', 'completed', 'incomplete')),
                    initial_story TEXT NOT NULL,
                    final_story TEXT NOT NULL,
                    hint_schedule TEXT NOT NULL,
                    planned_turn_count INTEGER NOT NULL,
                    current_turn_id INTEGER NOT NULL,
                    generation_source TEXT NOT NULL CHECK(generation_source IN ('live', 'mock')),
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    generation_params TEXT NOT NULL,
                    app_version TEXT NOT NULL,
                    prompt_version TEXT NOT NULL,
                    config TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT
                );
                CREATE TABLE IF NOT EXISTS turns (
                    session_id TEXT NOT NULL REFERENCES sessions(session_id),
                    turn_id INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('awaiting_hint', 'writing', 'completed')),
                    assigned_hint_type TEXT NOT NULL,
                    story_before TEXT NOT NULL,
                    final_hint_id TEXT,
                    user_text TEXT,
                    usage_label TEXT CHECK(usage_label IN ('used', 'adapted', 'not_used')),
                    swap_count INTEGER NOT NULL DEFAULT 0,
                    story_after TEXT,
                    started_at TEXT NOT NULL,
                    submitted_at TEXT,
                    turn_elapsed_seconds REAL,
                    PRIMARY KEY(session_id, turn_id)
                );
                CREATE TABLE IF NOT EXISTS hints (
                    hint_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    turn_id INTEGER NOT NULL,
                    hint_type TEXT NOT NULL,
                    hint_text TEXT NOT NULL,
                    normalized_text TEXT NOT NULL,
                    generation_source TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    shown_at TEXT NOT NULL,
                    replaced_at TEXT,
                    display_order_in_turn INTEGER NOT NULL,
                    outcome TEXT NOT NULL CHECK(outcome IN ('current', 'replaced', 'used', 'adapted', 'not_used')),
                    request_latency_seconds REAL,
                    FOREIGN KEY(session_id, turn_id) REFERENCES turns(session_id, turn_id),
                    UNIQUE(session_id, turn_id, display_order_in_turn),
                    UNIQUE(session_id, turn_id, normalized_text)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_current_hint
                ON hints(session_id, turn_id) WHERE outcome = 'current';
                CREATE TABLE IF NOT EXISTS questionnaires (
                    session_id TEXT PRIMARY KEY
                        REFERENCES sessions(session_id),
                    sensory_influence INTEGER NOT NULL
                        CHECK(sensory_influence BETWEEN 1 AND 5),
                    emotion_influence INTEGER NOT NULL
                        CHECK(emotion_influence BETWEEN 1 AND 5),
                    action_influence INTEGER NOT NULL
                        CHECK(action_influence BETWEEN 1 AND 5),
                    submitted_at TEXT NOT NULL
            );  
                     
            """)
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(questionnaires)").fetchall()
            }
            if "open_question" not in cols:
                conn.execute(
                    "ALTER TABLE questionnaires ADD COLUMN open_question TEXT NOT NULL DEFAULT ''"
                )
        finally:
            conn.close()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=15, uri=self._uri)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def _connection(self, write=False):
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _session(conn, session_id):
        row = conn.execute(
            "SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if row is None:
            raise KeyError("Session not found.")
        result = dict(row)
        result["is_demo"] = bool(result["is_demo"])
        for key in ("hint_schedule", "generation_params", "config"):
            result[key] = json.loads(result[key])
        return result

    @staticmethod
    def _turn(conn, session_id, turn_id):
        row = conn.execute(
            "SELECT * FROM turns WHERE session_id=? AND turn_id=?", (
                session_id, turn_id)
        ).fetchone()
        if row is None:
            raise ValueError("Round not found.")
        return dict(row)

    @staticmethod
    def _hint_dict(row):
        result = dict(row)
        result.pop("normalized_text", None)
        return result

    def _full_session(self, conn, session_id):
        result = self._session(conn, session_id)
        result["turns"] = []
        for row in conn.execute("SELECT * FROM turns WHERE session_id=? ORDER BY turn_id", (session_id,)):
            turn = dict(row)
            turn["hints"] = [self._hint_dict(hint) for hint in conn.execute(
                "SELECT * FROM hints WHERE session_id=? AND turn_id=? ORDER BY display_order_in_turn",
                (session_id, turn["turn_id"]),
            )]
            result["turns"].append(turn)
        return result

    def create_session(self, initial_story, participant_code, config):
        if not isinstance(initial_story, str) or not initial_story.strip():
            raise ValueError("Write a story opening first.")
        initial_story = initial_story.strip()
        config = _safe_config(config)
        schedule = config.get("hint_schedule", list(HINT_TYPES))
        if not isinstance(schedule, (list, tuple)) or not schedule or any(x not in HINT_TYPES for x in schedule):
            raise ValueError(
                "Choose a non-empty schedule of sensory, emotion, and action hints.")
        if len(initial_story) > config.get("max_story_chars", 2000):
            raise ValueError("The story opening is too long.")
        source = config.get("generation_source", "mock")
        if source not in ("live", "mock"):
            raise ValueError("Choose live or mock explicitly.")
        config.update({
            "hint_schedule": list(schedule), "generation_source": source,
            "provider": config.get("provider", "offline"),
            "model": config.get("model", "prepared-hints-v1"),
            "is_demo": bool(config.get("is_demo", True)),
            "app_version": config.get("app_version", "1.0"),
            "prompt_version": config.get("prompt_version", "1.0"),
        })
        if participant_code is not None:
            participant_code = str(participant_code).strip() or None
            if participant_code and len(participant_code) > 100:
                raise ValueError(
                    "Participant code must be at most 100 characters.")
        session_id, timestamp = str(uuid.uuid4()), _now()
        with self._connection(write=True) as conn:
            conn.execute("""
                INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                session_id, participant_code, int(config["is_demo"]), "active",
                initial_story, initial_story, json.dumps(
                    schedule), len(schedule), 1,
                source, config["provider"], config["model"], json.dumps(
                    config["generation_params"]),
                config["app_version"], config["prompt_version"], json.dumps(
                    config), timestamp, None,
            ))
            conn.execute("""
                INSERT INTO turns(session_id, turn_id, status, assigned_hint_type, story_before, started_at)
                VALUES (?,1,'awaiting_hint',?,?,?)
            """, (session_id, schedule[0], initial_story, timestamp))
        return session_id

    def get_session(self, session_id):
        with self._connection() as conn:
            return self._full_session(conn, session_id)

    def get_questionnaire(self, session_id):
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM questionnaires WHERE session_id=?",
                (session_id,)
            ).fetchone()
            return dict(row) if row else None

    def save_questionnaire(self, session_id, answers):
        fields = (
            "sensory_influence",
            "emotion_influence",
            "action_influence",
        )

        for field in fields:
            value = answers.get(field)
            if type(value) is not int or not 1 <= value <= 5:
                raise ValueError("Please answer all three questions.")

        open_text = answers.get("open_question", "")
        if open_text is None:
            open_text = ""
        if not isinstance(open_text, str):
            raise ValueError("Invalid open question answer.")
        open_text = open_text.strip()
        if len(open_text) > 2000:
            raise ValueError("Your answer is too long.")

        with self._connection(write=True) as conn:
            session = self._session(conn, session_id)

            if session["status"] != "completed":
                raise ValueError("The story must be completed first.")

            conn.execute("""
                INSERT INTO questionnaires (
                    session_id, sensory_influence,
                    emotion_influence, action_influence, open_question, submitted_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO NOTHING
            """, (
                session_id,
                answers["sensory_influence"],
                answers["emotion_influence"],
                answers["action_influence"],
                open_text,
                _now(),
            ))

    def list_sessions(self):
        with self._connection() as conn:
            return [self._session(conn, row["session_id"]) for row in conn.execute(
                "SELECT session_id FROM sessions ORDER BY started_at DESC"
            )]

    def add_hint(self, session_id, turn_id, hint_text, request_latency_seconds=None, expected_hint_id=None):
        if not isinstance(hint_text, str) or not hint_text.strip():
            raise ValueError("No valid hint was returned.")
        hint_text = " ".join(hint_text.split())
        normalized = re.sub(r"[^a-z0-9]+", " ", hint_text.casefold()).strip()
        with self._connection(write=True) as conn:
            session = self._session(conn, session_id)
            turn = self._turn(conn, session_id, turn_id)
            if session["status"] != "active" or session["current_turn_id"] != turn_id or turn["status"] == "completed":
                raise ValueError(
                    "This round is no longer active. Reload the saved session.")
            current = conn.execute(
                "SELECT * FROM hints WHERE session_id=? AND turn_id=? AND outcome='current'",
                (session_id, turn_id),
            ).fetchone()
            current_id = current["hint_id"] if current else None
            if expected_hint_id != current_id:
                raise ValueError(
                    "The hint changed in another request. Reload the saved session.")
            duplicate = conn.execute(
                "SELECT 1 FROM hints WHERE session_id=? AND turn_id=? AND normalized_text=?",
                (session_id, turn_id, normalized),
            ).fetchone()
            if duplicate:
                raise ValueError("This hint was already shown in this round.")
            timestamp, hint_id = _now(), str(uuid.uuid4())
            order = conn.execute(
                "SELECT COUNT(*) FROM hints WHERE session_id=? AND turn_id=?", (session_id, turn_id)
            ).fetchone()[0] + 1
            if current:
                conn.execute(
                    "UPDATE hints SET outcome='replaced', replaced_at=? WHERE hint_id=?",
                    (timestamp, current_id),
                )
            conn.execute("""
                INSERT INTO hints VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                hint_id, session_id, turn_id, turn["assigned_hint_type"], hint_text, normalized,
                session["generation_source"], session["provider"], session["model"], timestamp,
                None, order, "current", request_latency_seconds,
            ))
            conn.execute(
                "UPDATE turns SET status='writing', swap_count=? WHERE session_id=? AND turn_id=?",
                (order - 1, session_id, turn_id),
            )
            row = conn.execute(
                "SELECT * FROM hints WHERE hint_id=?", (hint_id,)).fetchone()
            return self._hint_dict(row)

    def submit_turn(self, session_id, turn_id, user_text, usage_label, expected_hint_id):
        with self._connection(write=True) as conn:
            session = self._session(conn, session_id)
            turn = self._turn(conn, session_id, turn_id)
            if turn["status"] == "completed":
                return self._full_session(conn, session_id)
            if session["status"] != "active" or session["current_turn_id"] != turn_id:
                raise ValueError(
                    "This round is no longer active. Reload the saved session.")
            if not isinstance(user_text, str) or not user_text.strip():
                raise ValueError("Write what happens next before submitting.")
            user_text = user_text.strip()
            if len(user_text) > session["config"].get("max_text_chars", 4000):
                raise ValueError("Your new text is too long.")
            if usage_label not in USAGE_LABELS:
                raise ValueError("Choose how you used the current hint.")
            current = conn.execute(
                "SELECT * FROM hints WHERE session_id=? AND turn_id=? AND outcome='current'",
                (session_id, turn_id),
            ).fetchone()
            if not current or expected_hint_id != current["hint_id"]:
                raise ValueError("Rate the current hint before submitting.")
            timestamp = _now()
            elapsed = max(0.0, (datetime.fromisoformat(
                timestamp) - datetime.fromisoformat(turn["started_at"])).total_seconds())
            story_after = turn["story_before"] + "\n\n" + user_text
            conn.execute("""
                UPDATE turns SET status='completed', final_hint_id=?, user_text=?, usage_label=?,
                story_after=?, submitted_at=?, turn_elapsed_seconds=? WHERE session_id=? AND turn_id=?
            """, (current["hint_id"], user_text, usage_label, story_after, timestamp, elapsed, session_id, turn_id))
            conn.execute("UPDATE hints SET outcome=? WHERE hint_id=?",
                         (usage_label, current["hint_id"]))
            if turn_id == session["planned_turn_count"]:
                conn.execute(
                    "UPDATE sessions SET final_story=?, status='completed', ended_at=? WHERE session_id=?",
                    (story_after, timestamp, session_id),
                )
            else:
                next_turn = turn_id + 1
                conn.execute("""
                    INSERT INTO turns(session_id, turn_id, status, assigned_hint_type, story_before, started_at)
                    VALUES (?,?,'awaiting_hint',?,?,?)
                """, (session_id, next_turn, session["hint_schedule"][next_turn - 1], story_after, timestamp))
                conn.execute(
                    "UPDATE sessions SET final_story=?, current_turn_id=? WHERE session_id=?",
                    (story_after, next_turn, session_id),
                )
            return self._full_session(conn, session_id)

    def mark_incomplete(self, session_id):
        with self._connection(write=True) as conn:
            self._session(conn, session_id)
            conn.execute(
                "UPDATE sessions SET status='incomplete', ended_at=? WHERE session_id=? AND status='active'",
                (_now(), session_id),
            )

    def resume_session(self, session_id):
        with self._connection(write=True) as conn:
            self._session(conn, session_id)
            conn.execute(
                "UPDATE sessions SET status='active', ended_at=NULL WHERE session_id=? AND status='incomplete'",
                (session_id,),
            )
            return self._full_session(conn, session_id)

    def export_json(self, session_id):
        result = self.get_session(session_id)
        result["metrics"] = self.metrics(session_id)
        return json.dumps(result, indent=2, ensure_ascii=False)

    def export_csv(self, session_id, kind):
        session = self.get_session(session_id)
        common = ["session_id", "session_status", "is_demo",
                  "generation_source", "provider", "model"]
        if kind == "turns":
            fields = common + [
                "turn_id", "status", "assigned_hint_type", "story_before", "final_hint_id",
                "user_text", "usage_label", "swap_count", "story_after", "started_at",
                "submitted_at", "turn_elapsed_seconds",
            ]
            records = [{**turn} for turn in session["turns"]]
        elif kind == "hints":
            fields = common + [
                "hint_id", "turn_id", "hint_type", "hint_text", "shown_at", "replaced_at",
                "display_order_in_turn", "outcome", "request_latency_seconds",
            ]
            records = [hint for turn in session["turns"]
                       for hint in turn["hints"]]

        elif kind == "questionnaire":
            questionnaire = self.get_questionnaire(session_id)

            fields = common + [
                "sensory_influence",
                "emotion_influence",
                "action_influence",
                "open_question",
                "submitted_at",
            ]
            records = [questionnaire] if questionnaire else []

        else:
            raise ValueError(
                "CSV kind must be turns, hints, or questionnaire.")
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(
            stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for record in records:
            metadata = {key: session[key]
                        for key in common if key != "session_status"}
            metadata["session_status"] = session["status"]
            writer.writerow({**record, **metadata})
        return stream.getvalue()

    def metrics(self, session_id):
        session = self.get_session(session_id)
        result = []
        for hint_type in HINT_TYPES:
            turns = [turn for turn in session["turns"]
                     if turn["assigned_hint_type"] == hint_type and turn["status"] == "completed"]
            count = len(turns)
            item = {"hint_type": hint_type, "completed_turns": count}
            for label in USAGE_LABELS:
                item[label] = sum(turn["usage_label"] ==
                                  label for turn in turns)
            item["swaps"] = sum(turn["swap_count"] for turn in turns)
            item["final_hint_uptake_rate"] = (
                item["used"] + item["adapted"]) / count if count else None
            item["adaptation_rate"] = item["adapted"] / \
                count if count else None
            item["nonuse_rate"] = item["not_used"] / count if count else None
            item["mean_swaps_per_turn"] = item["swaps"] / \
                count if count else None
            result.append(item)
        return result
