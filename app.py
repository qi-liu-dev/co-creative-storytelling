"""A small writing desk for the co-creative storytelling demo."""

from html import escape
from pathlib import Path

import streamlit as st

from config import get_settings, session_config
from generation import GenerationError, generate_hint
from storage import Storage


st.set_page_config(page_title="Co-Creative Storytelling",
                   page_icon="✍️", layout="wide")
try:
    settings = get_settings()
except (ValueError, OSError):
    st.error(
        "Configuration error. Check the values in your local .env file, then restart the app.")
    st.stop()
store = Storage(settings.data_dir / "stories.sqlite3")

USAGE = {
    "used": "Used — I used the main idea as given.",
    "adapted": "Adapted — I changed the idea before using it.",
    "not_used": "Not used — I continued without using this hint.",
}


def current_turn(session):
    return next(t for t in session["turns"] if t["turn_id"] == session["current_turn_id"])


def current_hint(turn):
    return next((h for h in turn["hints"] if h["outcome"] == "current"), None)


def clear_editor():
    st.session_state["draft"] = ""
    st.session_state["usage"] = None
    st.session_state["generation_error"] = None
    st.session_state["notice"] = None
    st.session_state["pending_generation"] = None
    st.session_state["busy"] = False


def queue_hint(session, expected_hint_id=None):
    turn = current_turn(session)
    st.session_state["pending_generation"] = {
        "session_id": session["session_id"],
        "turn_id": turn["turn_id"],
        "expected_hint_id": expected_hint_id,
    }
    st.session_state["busy"] = True
    st.session_state["generation_error"] = None


def start_session():
    if st.session_state.get("busy") or st.session_state.get("session_id"):
        return
    opening = st.session_state.get("opening", "").strip()
    if not opening:
        st.session_state["notice"] = "Please write a story opening first."
        return
    try:
        config = session_config(
            st.session_state["source"], st.session_state["turn_count"])
        sid = store.create_session(
            opening, st.session_state.get("participant_code", ""), config)
    except ValueError as exc:
        st.session_state["notice"] = str(exc)
        return
    clear_editor()
    st.session_state["session_id"] = sid
    st.query_params["session"] = sid
    queue_hint(store.get_session(sid))


def load_example():
    from config import DEMO_OPENING

    st.session_state["opening"] = DEMO_OPENING


def change_hint(sid, turn_id, hint_id):
    if st.session_state.get("busy"):
        return
    session = store.get_session(sid)
    if session["status"] != "active" or session["current_turn_id"] != turn_id:
        return
    hint = current_hint(current_turn(session))
    if not hint or hint["hint_id"] != hint_id:
        return
    queue_hint(session, hint_id)


def retry_hint():
    if st.session_state.get("busy"):
        return
    session = store.get_session(st.session_state["session_id"])
    hint = current_hint(current_turn(session))
    queue_hint(session, hint["hint_id"] if hint else None)


def submit(sid, turn_id, hint_id):
    if st.session_state.get("busy"):
        return
    saved = store.get_session(sid)
    if saved["status"] != "active" or saved["current_turn_id"] != turn_id:
        return
    if current_turn(saved)["status"] == "completed":
        return
    try:
        session = store.submit_turn(
            sid, turn_id, st.session_state.get("draft", ""),
            st.session_state.get("usage"), hint_id,
        )
    except (ValueError, KeyError) as exc:
        st.session_state["notice"] = str(exc)
        return
    clear_editor()
    if session["status"] != "completed":
        queue_hint(session)


def leave_session():
    sid = st.session_state.get("session_id")
    if sid:
        store.mark_incomplete(sid)
    clear_editor()
    st.session_state["session_id"] = None
    st.query_params.clear()


def resume():
    sid = st.session_state.get("resume_id", "").strip()
    try:
        store.get_session(sid)
    except KeyError:
        st.session_state["notice"] = "Session not found. Check the session ID."
        return
    old_sid = st.session_state.get("session_id")
    if old_sid == sid:
        return
    if old_sid:
        store.mark_incomplete(old_sid)
    store.resume_session(sid)
    clear_editor()
    st.session_state["session_id"] = sid
    st.query_params["session"] = sid


def process_generation():
    request = st.session_state.pop("pending_generation", None)
    if not request:
        return
    try:
        session = store.get_session(request["session_id"])
        turn = next(t for t in session["turns"]
                    if t["turn_id"] == request["turn_id"])
        # with st.spinner("Finding a small hint for your story…"):
        #     result = generate_hint(
        #         turn["story_before"], turn["assigned_hint_type"],
        #         [h["hint_text"] for h in turn["hints"]], session["config"],
        #     )
        with st.spinner("Finding a small hint for your story."):
            result = generate_hint(
                turn["story_before"],
                turn["assigned_hint_type"],
                [h["hint_text"] for h in turn["hints"]],
                session["config"],
                turn_id=turn["turn_id"],
                planned_turn_count=session["planned_turn_count"],
            )
            store.add_hint(
                request["session_id"], request["turn_id"], result["hint_text"],
                result.get(
                    "request_latency_seconds"), request["expected_hint_id"],
            )
        st.session_state["reset_usage_next_run"] = True
        if request["expected_hint_id"] and st.session_state.get("draft", "").strip():
            st.session_state["notice"] = "Your draft is kept. Please rate the new hint before submitting."
        else:
            st.session_state["notice"] = None
    except GenerationError as exc:
        st.session_state["generation_error"] = str(exc)
    except (ValueError, KeyError):
        st.session_state["generation_error"] = "This round changed in another window. Review the saved hint and retry."
    finally:
        st.session_state["busy"] = False
    st.rerun()


def export_panel(session):
    with st.expander("Session records & export", expanded=session["status"] == "completed"):
        st.caption(f"Session ID: {session['session_id']}")
        st.caption(
            f"{session['status'].capitalize()} · {session['generation_source']} · "
            f"{'Demo data' if session['is_demo'] else 'Non-demo data'}"
        )
        questionnaire = store.get_questionnaire(session["session_id"])

        downloads = [
            ("session.json", store.export_json(
                session["session_id"]), "application/json"),
            ("turns.csv", store.export_csv(
                session["session_id"], "turns"), "text/csv"),
            ("hints.csv", store.export_csv(
                session["session_id"], "hints"), "text/csv"),
        ]

        if questionnaire is not None:
            downloads.append((
                "questionnaire.csv",
                store.export_csv(session["session_id"], "questionnaire"),
                "text/csv",
            ))

        columns = st.columns(len(downloads))

        for column, (filename, content, mime) in zip(columns, downloads):
            column.download_button(
                f"Download {filename}",
                content.encode("utf-8"),
                file_name=filename,
                mime=mime,
                key=f"download_{filename}",
                on_click="ignore",
                disabled=st.session_state.get("busy", False),
                width="stretch",
            )
        rows = []
        for item in store.metrics(session["session_id"]):
            row = dict(item)
            for key in ("final_hint_uptake_rate", "adaptation_rate", "nonuse_rate"):
                row[key] = "N/A" if row[key] is None else f"{row[key]:.1%}"
            mean = row["mean_swaps_per_turn"]
            row["mean_swaps_per_turn"] = "N/A" if mean is None else f"{mean:.2f}"
            rows.append(row)
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption(
            "Rates use completed rounds only. Final hint uptake = (used + adapted) / completed rounds. "
            "N/A means no completed rounds. Swaps describe replaced hints; they are separate from not used."
        )
        st.caption(
            "Usage is the writer's self-report. Elapsed time includes thinking, waiting and time away. "
            "These counts do not measure creativity, inspiration or control."
        )


css = Path(__file__).with_name("styles.css").read_text(encoding="utf-8")
st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)

for key, value in {"session_id": None, "busy": False, "notice": None, "generation_error": None}.items():
    if key not in st.session_state:
        st.session_state[key] = value

if st.session_state.pop("reset_usage_next_run", False):
    st.session_state["usage"] = None

if "bootstrapped" not in st.session_state:
    st.session_state["bootstrapped"] = True
    requested = st.query_params.get("session")
    if requested:
        try:
            store.resume_session(requested)
            st.session_state["session_id"] = requested
        except KeyError:
            st.session_state["notice"] = "Session not found. Start a new story or check the session ID."

session = store.get_session(
    st.session_state["session_id"]) if st.session_state["session_id"] else None
busy = st.session_state["busy"]

with st.sidebar:
    st.markdown("### Writing desk")
    st.caption("Group 2 · Computational Creativity")
    st.checkbox("Show hint category", key="show_category",
                value=False, disabled=busy)
    with st.expander("Demo settings", expanded=not bool(session)):
        if session:
            st.caption("Settings are locked for this session.")
            st.write(
                f"{session['planned_turn_count']} rounds · {session['generation_source']}")
        else:
            st.selectbox("Hint source", ["mock", "live"], key="source",
                         index=0 if settings.default_source == "mock" else 1,
                         format_func=lambda s: "Offline demo (mock)" if s == "mock" else "Live model",
                         disabled=busy)
            # st.selectbox("Number of rounds", [3, 6], key="turn_count", disabled=busy)
            # st.caption(f"Demo order: {' → '.join(settings.hint_schedule)}, repeated for six rounds.")
            turn_options = [3, 4, 5, 6]
            st.selectbox("Number of rounds", turn_options,
                         key="turn_count", disabled=busy)
            selected_rounds = st.session_state.get(
                "turn_count", turn_options[0])
            st.caption(
                f"Demo order: {' → '.join(settings.hint_schedule)}, repeated across {selected_rounds} rounds.")
            st.caption(
                "All sessions in this prototype are marked as demo data.")
            if st.session_state.get("source") == "live" and not settings.api_key_configured:
                st.warning(
                    "Live generation is not configured. Add an API key to your local .env file and restart.")
    with st.expander("Resume a saved session"):
        st.text_input("Session ID", key="resume_id", disabled=busy)
        st.button("Resume session", key="resume",
                  on_click=resume, disabled=busy)
        recent = store.list_sessions()[:8]
        for item in recent:
            st.caption(
                f"{item['session_id']} · {item['status']} · {item['generation_source']}")
    if session:
        st.caption("Keep this ID or bookmark the page to resume:")
        st.code(session["session_id"], language=None)
        st.button("Start new session", key="new", on_click=leave_session, disabled=busy,
                  width="stretch")
        if session["status"] != "completed":
            st.button("Save & leave", key="leave", on_click=leave_session, disabled=busy,
                      width="stretch")

st.markdown(
    '<div class="masthead"><span>Group 02 / Computational Creativity</span>'
    '<span>A writing study</span></div>', unsafe_allow_html=True,
)
st.title("Co-Creative Storytelling")
st.markdown('<p class="deck">The AI offers a hint. You write the story.</p>',
            unsafe_allow_html=True)

source = session["generation_source"] if session else st.session_state.get(
    "source", settings.default_source)
if source == "mock":
    st.markdown(
        '<div class="mode-line" role="status"><span class="mode-tag offline">Offline demo</span>'
        '<span>Preset hints · Demo data</span></div>', unsafe_allow_html=True,
    )
else:
    st.markdown(
        '<div class="mode-line" role="status"><span class="mode-tag">Live model</span>'
        '<span>Demo data</span></div>', unsafe_allow_html=True,
    )

if st.session_state["notice"]:
    st.markdown(f'<p class="editor-note" role="status">{escape(st.session_state["notice"])}</p>',
                unsafe_allow_html=True)

if not session:
    left, right = st.columns([1.7, 1], gap="large")
    with left:
        st.subheader("Every story starts somewhere.")
        st.text_area("Your story opening", key="opening", height=170,
                     max_chars=settings.max_story_chars, placeholder="Write one to three sentences…")
        st.button("Use fishing boat example",
                  key="example", on_click=load_example)
        st.text_input("Anonymous participant code (optional)",
                      key="participant_code", max_chars=80)
        st.button("Start writing", type="primary", key="start", on_click=start_session,
                  disabled=not st.session_state.get("opening", "").strip())
    with right:
        st.subheader("One small possibility.")
        st.markdown(
            '<p class="opening-question">Can a hint from AI change what you write next?</p>',
            unsafe_allow_html=True,
        )
        st.write(
            "You will see one short hint each round. Use its main idea, change it, or follow your own direction.")
        st.write(
            "Want another possibility? Get another hint before submitting your next line.")
        st.caption(
            "Hints stay separate from the story. Only the words you submit become part of it.")
elif session["status"] == "completed":
    st.success("Your story is complete.")
    st.subheader("Your story")
    st.markdown(
        f'<div class="story-paper">{escape(session["final_story"])}</div>', unsafe_allow_html=True)
    st.write(
        f"{session['planned_turn_count']} rounds completed. Your story and hint history are saved.")
    questionnaire = store.get_questionnaire(session["session_id"])

    if questionnaire is None:
        st.divider()
        st.subheader("Post-session Questionnaire")
        st.write(
            "Please indicate how much each type of AI hint "
            "influenced what you wrote next."
        )

        scale = {
            1: "Strongly disagree",
            2: "Disagree",
            3: "Neither agree nor disagree",
            4: "Agree",
            5: "Strongly agree",
        }

        with st.form(key=f"questionnaire_{session['session_id']}"):
            sensory = st.radio(
                "1. The AI hints gave me new ideas for the story.",
                options=list(scale),
                format_func=lambda x: f"{x} – {scale[x]}",
                index=None,
                horizontal=True,
            )

            emotion = st.radio(
                "2. I felt in control of how the story developed.",
                options=list(scale),
                format_func=lambda x: f"{x} – {scale[x]}",
                index=None,
                horizontal=True,
            )

            action = st.radio(
                "3. The story felt like my own work.",
                options=list(scale),
                format_func=lambda x: f"{x} – {scale[x]}",
                index=None,
                horizontal=True,
            )

            open_question = st.text_area(
                "4. Anything else you'd like to say to the developers?",
                placeholder="Write any additional thoughts or feedback here.",
                height=100,
                max_chars=2000,
            )

            submitted = st.form_submit_button(
                "Submit questionnaire",
                type="primary",
                width="stretch",
            )

        if submitted:
            answers = {
                "sensory_influence": sensory,
                "emotion_influence": emotion,
                "action_influence": action,
                "open_question": open_question,
            }

            try:
                store.save_questionnaire(
                    session["session_id"], answers
                )
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    else:
        st.success("Thank you for completing the questionnaire.")

    export_panel(session)
else:
    turn = current_turn(session)
    hint = current_hint(turn)
    st.write(f"**Round {turn['turn_id']} of {session['planned_turn_count']}**")
    st.progress((turn["turn_id"] - 1) / session["planned_turn_count"])
    left, right = st.columns([1.7, 1], gap="large")
    with left:
        st.subheader("Your story")
        st.markdown(
            f'<div class="story-paper">{escape(session["final_story"])}</div>', unsafe_allow_html=True)
        st.text_area("Write what happens next", key="draft", height=160,
                     max_chars=session["config"]["max_text_chars"],
                     placeholder="Write the next one or two sentences…", disabled=busy)
        st.radio("How did you use the current hint?", list(USAGE), key="usage", index=None,
                 format_func=USAGE.get, disabled=busy or not hint)
        if not st.session_state.get("usage"):
            st.caption(
                "Choose how you used the current hint before submitting.")
        valid = bool(hint and st.session_state.get(
            "draft", "").strip() and st.session_state.get("usage"))
        st.button("Finish story" if turn["turn_id"] == session["planned_turn_count"] else "Submit & continue",
                  type="primary", key="submit", on_click=submit,
                  args=(session["session_id"], turn["turn_id"],
                        hint["hint_id"] if hint else None),
                  disabled=busy or not valid, width="stretch")
    with right:
        st.subheader("AI hint")
        if st.session_state.get("show_category"):
            st.caption(f"{turn['assigned_hint_type'].capitalize()} hint")
        if hint:
            st.markdown(
                f'<div class="hint-paper">{escape(hint["hint_text"])}</div>', unsafe_allow_html=True)
            st.button("Get another hint", key="swap", on_click=change_hint,
                      args=(session["session_id"],
                            turn["turn_id"], hint["hint_id"]),
                      disabled=busy, width="stretch")
            st.caption("A hint is a possibility. You decide what happens.")
        else:
            st.write("Your story is saved. The next hint is not ready yet.")
        if st.session_state["generation_error"]:
            st.error(st.session_state["generation_error"])
        if not hint or st.session_state["generation_error"]:
            st.button("Retry", key="retry", on_click=retry_hint, disabled=busy,
                      width="stretch")
    export_panel(session)

process_generation()
