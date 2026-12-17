"""One writing page for the local demo and the online study."""

from html import escape
from pathlib import Path

import streamlit as st

from config import TURN_COUNTS, get_settings, session_config
from generation import GenerationError, generate_hint
from storage import Storage, StorageError


st.set_page_config(page_title="Co-Creative Storytelling",
                   page_icon="✍️", layout="wide")

STORAGE_NOTICE = "We couldn't confirm the latest changes. Keep this tab open and try again."


def retry_connection():
    # Keep drafts when the database is temporarily unavailable.
    for key in ("opening", "consent", "draft", "usage", "inspiration", "agency", "ownership", "open_question"):
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]
    st.error(STORAGE_NOTICE)
    st.button("Try again", key="retry_connection")
    st.stop()


try:
    settings = get_settings()
except (ValueError, OSError):
    st.error("Configuration error. Check the app settings and restart the app.")
    st.stop()

scope = ("study", settings.default_source) if settings.study_mode else ("demo",)
if st.session_state.get("scope", ("demo",)) != scope:
    st.session_state.clear()
st.session_state["scope"] = scope

if settings.study_mode:
    from postgres_storage import study_store

    # Study sessions belong to this Streamlit connection only.
    if "session" in st.query_params:
        del st.query_params["session"]
    try:
        store = study_store(settings.database_url)
    except StorageError:
        retry_connection()
else:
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


def queue_hint(sid, turn_id, expected_hint_id=None):
    if st.session_state.get("busy") or sid != st.session_state.get("session_id"):
        return
    st.session_state["pending_generation"] = {
        "session_id": sid,
        "turn_id": turn_id,
        "expected_hint_id": expected_hint_id,
    }
    st.session_state["busy"] = True
    st.session_state["generation_error"] = None
    st.session_state["notice"] = None


def start_session():
    if st.session_state.get("busy") or st.session_state.get("session_id"):
        return
    opening = st.session_state.get("opening", "").strip()
    if not opening:
        st.session_state["notice"] = "Please write a story opening first."
        return
    try:
        if settings.study_mode:
            if not st.session_state.get("consent"):
                st.session_state["notice"] = "Please read the study information and confirm your choice."
                return
            config = session_config(settings.default_source, settings.study_rounds, settings=settings)
            sid = store.create_session(opening, None, config, consent=True)
        else:
            config = session_config(
                st.session_state["source"], st.session_state["turn_count"], settings=settings)
            sid = store.create_session(
                opening, st.session_state.get("participant_code", ""), config)
    except StorageError:
        st.session_state["notice"] = STORAGE_NOTICE
        return
    except ValueError as exc:
        st.session_state["notice"] = str(exc)
        return
    clear_editor()
    st.session_state["session_id"] = sid
    if not settings.study_mode:
        st.query_params["session"] = sid
    queue_hint(sid, 1)


def load_example():
    from config import DEMO_OPENING

    st.session_state["opening"] = DEMO_OPENING


def submit(sid, turn_id, hint_id):
    if st.session_state.get("busy") or sid != st.session_state.get("session_id"):
        return
    try:
        session = store.submit_turn(
            sid, turn_id, st.session_state.get("draft", ""),
            st.session_state.get("usage"), hint_id,
        )
    except StorageError:
        st.session_state["notice"] = STORAGE_NOTICE
        return
    except (ValueError, KeyError) as exc:
        st.session_state["notice"] = str(exc)
        return
    clear_editor()
    if session["status"] == "active" and current_turn(session)["status"] == "awaiting_hint":
        queue_hint(sid, session["current_turn_id"])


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


def process_generation(session):
    request = st.session_state.pop("pending_generation", None)
    if not request:
        return
    try:
        if (not session or session["status"] != "active"
                or session["session_id"] != request["session_id"]
                or session["current_turn_id"] != request["turn_id"]):
            raise ValueError("This round changed.")
        turn = current_turn(session)
        hint = current_hint(turn)
        if (hint["hint_id"] if hint else None) != request["expected_hint_id"]:
            raise ValueError("This hint changed.")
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
    except StorageError:
        st.session_state["generation_error"] = STORAGE_NOTICE
    except GenerationError as exc:
        if settings.study_mode and session["generation_source"] == "live":
            st.session_state["generation_error"] = "We couldn't get a hint right now. Please try again."
        else:
            st.session_state["generation_error"] = str(exc)
    except (ValueError, KeyError):
        st.session_state["generation_error"] = "This round changed in another window. Review the saved hint and retry."
    finally:
        st.session_state["busy"] = False
    st.rerun()


def study_consent():
    st.subheader("Before you begin")
    st.write(
        "For our Computational Creativity course, we’re studying how AI hints shape short stories."
    )
    st.write(
        "Under a random code, our team saves your submitted writing, hints, swaps, "
        "choices, timing and questionnaire responses. Participation is voluntary. "
        "You can stop at any time. Submitted work stays saved even if you stop early."
    )
    if settings.default_source == "live":
        st.write("We send your story so far to Google Gemini to generate each hint.")
    if settings.study_retention:
        st.caption(f"Data retention · {settings.study_retention}")
    if settings.study_contact:
        st.caption(f"Study contact · {settings.study_contact}")
    st.checkbox("I have read the study information and agree to participate.", key="consent")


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

if not settings.study_mode and "bootstrapped" not in st.session_state:
    st.session_state["bootstrapped"] = True
    requested = st.query_params.get("session")
    if requested:
        try:
            store.resume_session(requested)
            st.session_state["session_id"] = requested
        except KeyError:
            st.session_state["notice"] = "Session not found. Start a new story or check the session ID."

try:
    session = store.get_session(
        st.session_state["session_id"]) if st.session_state["session_id"] else None
except StorageError:
    retry_connection()
except KeyError:
    st.error("This story is no longer available.")
    st.stop()
busy = st.session_state["busy"]

if not settings.study_mode:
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
                selected_rounds = st.selectbox("Number of rounds", TURN_COUNTS,
                                               key="turn_count", disabled=busy)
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

if settings.study_mode:
    preview = settings.default_source == "mock"
    badge = "Mock preview" if preview else "Live model"
    label = "Preset hints · Test data" if preview else "Writing study"
    st.markdown(
        f'<div class="mode-line" role="status"><span class="mode-tag">{badge}</span>'
        f'<span>{label} · {settings.study_rounds} rounds</span></div>', unsafe_allow_html=True,
    )
elif (session["generation_source"] if session else st.session_state.get("source")) == "mock":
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
    left, right = st.columns([1.3, 1] if settings.study_mode else [1.7, 1], gap="large")
    with left:
        st.subheader("Every story starts somewhere.")
        if settings.study_mode:
            st.write(
                f"Write an opening, then continue your story for {settings.study_rounds} rounds. "
                "Each time, use the hint, change it, skip it or ask for another. "
                "A short questionnaire follows your last round."
            )
            st.caption("Please leave out names and other details that could identify real people.")
        st.text_area("Your story opening", key="opening", height=170,
                     max_chars=settings.max_story_chars, placeholder="Write one to three sentences…")
        if settings.study_mode:
            st.caption("Keep this tab open. You can’t return to this story after refreshing or closing it.")
        else:
            st.button("Use fishing boat example",
                      key="example", on_click=load_example)
            st.text_input("Anonymous participant code (optional)",
                          key="participant_code", max_chars=80)
    with right:
        if settings.study_mode:
            study_consent()
        else:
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
    controls = right if settings.study_mode else left
    ready = bool(st.session_state.get("opening", "").strip())
    if settings.study_mode:
        ready = ready and st.session_state.get("consent", False)
    controls.button("Start writing", type="primary", key="start", on_click=start_session,
                    disabled=not ready)
elif session["status"] == "completed":
    st.success("Your story is complete.")
    st.subheader("Your story")
    st.markdown(
        f'<div class="story-paper">{escape(session["final_story"])}</div>', unsafe_allow_html=True)
    st.write(
        f"{session['planned_turn_count']} rounds completed. Your story and hint history are saved.")
    try:
        questionnaire = store.get_questionnaire(session["session_id"])
    except StorageError:
        retry_connection()

    if questionnaire is None:
        st.divider()
        st.subheader("Post-session Questionnaire")
        st.write("Rate each statement about this writing session. The last question is optional.")

        scale = {
            1: "Strongly disagree",
            2: "Disagree",
            3: "Neither agree nor disagree",
            4: "Agree",
            5: "Strongly agree",
        }

        form_key = "questionnaire" if settings.study_mode else f"questionnaire_{session['session_id']}"
        with st.form(key=form_key):
            inspiration = st.radio(
                "1. The AI hints gave me new ideas for the story.",
                key="inspiration",
                options=list(scale),
                format_func=lambda x: f"{x} – {scale[x]}",
                index=None,
                horizontal=True,
            )

            agency = st.radio(
                "2. I felt in control of how the story developed.",
                key="agency",
                options=list(scale),
                format_func=lambda x: f"{x} – {scale[x]}",
                index=None,
                horizontal=True,
            )

            ownership = st.radio(
                "3. The story felt like my own work.",
                key="ownership",
                options=list(scale),
                format_func=lambda x: f"{x} – {scale[x]}",
                index=None,
                horizontal=True,
            )

            open_question = st.text_area(
                "4. Anything else you'd like to say to the developers?",
                key="open_question",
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
                "inspiration": inspiration,
                "agency": agency,
                "ownership": ownership,
                "open_question": open_question,
            }

            try:
                store.save_questionnaire(
                    session["session_id"], answers
                )
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
            except StorageError:
                st.error(STORAGE_NOTICE)

    else:
        st.success("Thank you for completing the questionnaire. Your responses have been saved.")

    if not settings.study_mode:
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
        if settings.study_mode or st.session_state.get("show_category"):
            st.caption(f"{turn['assigned_hint_type'].capitalize()} hint")
        if hint:
            st.markdown(
                f'<div class="hint-paper">{escape(hint["hint_text"])}</div>', unsafe_allow_html=True)
            st.button("Get another hint", key="swap", on_click=queue_hint,
                      args=(session["session_id"],
                            turn["turn_id"], hint["hint_id"]),
                      disabled=busy, width="stretch")
            st.caption("A hint is a possibility. You decide what happens.")
        else:
            st.write("Your story is saved. The next hint is not ready yet.")
        if st.session_state["generation_error"]:
            st.error(st.session_state["generation_error"])
        if not hint or st.session_state["generation_error"]:
            st.button("Retry", key="retry", on_click=queue_hint, disabled=busy,
                      args=(session["session_id"], turn["turn_id"], hint["hint_id"] if hint else None),
                      width="stretch")
    if not settings.study_mode:
        export_panel(session)

process_generation(session)
