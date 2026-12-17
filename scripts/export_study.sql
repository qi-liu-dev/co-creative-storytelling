-- Run one query at a time in the Neon SQL Editor. Download each result as CSV.
-- These queries keep live study data, including partial stories.

-- sessions.csv
SELECT s.session_id, s.participant_code, s.status, s.consented_at, s.consent_version,
       s.started_at, s.ended_at, s.planned_turn_count, s.hint_schedule,
       s.generation_source, s.provider, s.model, s.generation_params,
       s.app_version, s.prompt_version, s.initial_story, s.final_story,
       (SELECT count(*) FROM story_study.turns t
        WHERE t.session_id = s.session_id AND t.status = 'completed') AS completed_turns,
       q.submitted_at AS questionnaire_submitted_at
FROM story_study.sessions s
LEFT JOIN story_study.questionnaires q USING (session_id)
WHERE s.is_demo = 0 AND s.generation_source = 'live' AND s.consented_at IS NOT NULL
ORDER BY s.started_at, s.session_id;

-- turns.csv
SELECT t.*
FROM story_study.turns t JOIN story_study.sessions s USING (session_id)
WHERE s.is_demo = 0 AND s.generation_source = 'live' AND s.consented_at IS NOT NULL
ORDER BY s.started_at, t.session_id, t.turn_id;

-- hints.csv
SELECT h.session_id, h.turn_id, h.hint_id, h.hint_type, h.hint_text, h.display_order_in_turn,
       h.shown_at, h.replaced_at, h.outcome, h.request_latency_seconds, h.provider, h.model
FROM story_study.hints h JOIN story_study.sessions s USING (session_id)
WHERE s.is_demo = 0 AND s.generation_source = 'live' AND s.consented_at IS NOT NULL
ORDER BY s.started_at, h.session_id, h.turn_id, h.display_order_in_turn;

-- questionnaires.csv
SELECT q.session_id, q.questionnaire_version, q.inspiration, q.agency, q.ownership,
       q.open_question, q.submitted_at
FROM story_study.questionnaires q JOIN story_study.sessions s USING (session_id)
WHERE s.is_demo = 0 AND s.generation_source = 'live' AND s.consented_at IS NOT NULL
ORDER BY s.started_at, q.session_id;
