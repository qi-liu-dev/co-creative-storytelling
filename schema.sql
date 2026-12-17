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
    ended_at TEXT,
    consented_at TEXT,
    consent_version TEXT,
    CHECK (is_demo = 1 OR (consented_at IS NOT NULL AND consent_version IS NOT NULL))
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
    turn_elapsed_seconds DOUBLE PRECISION,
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
    request_latency_seconds DOUBLE PRECISION,
    FOREIGN KEY(session_id, turn_id) REFERENCES turns(session_id, turn_id),
    UNIQUE(session_id, turn_id, display_order_in_turn),
    UNIQUE(session_id, turn_id, normalized_text)
);

CREATE UNIQUE INDEX IF NOT EXISTS one_current_hint
ON hints(session_id, turn_id) WHERE outcome = 'current';

CREATE TABLE IF NOT EXISTS questionnaires (
    session_id TEXT PRIMARY KEY REFERENCES sessions(session_id),
    inspiration INTEGER NOT NULL CHECK(inspiration BETWEEN 1 AND 5),
    agency INTEGER NOT NULL CHECK(agency BETWEEN 1 AND 5),
    ownership INTEGER NOT NULL CHECK(ownership BETWEEN 1 AND 5),
    open_question TEXT NOT NULL DEFAULT '',
    questionnaire_version TEXT NOT NULL,
    submitted_at TEXT NOT NULL
);
