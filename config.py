"""Shared defaults and safe, persistent session settings."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from urllib.parse import quote, urlsplit


APP_VERSION = "0.2.0"
PROMPT_VERSION = "hint-phrase-v1"
PROJECT_ROOT = Path(__file__).resolve().parent
DEMO_OPENING = "The fishing boat slid into a bay thick with fog."
HINT_TYPES = ("sensory", "emotion", "action")
# TURN_COUNTS = (3, 6)
TURN_COUNTS = (3, 4, 5, 6)
MOCK_MODEL = "offline-hints-v1"
GEMINI_MODEL = "gemini-3.1-flash-lite"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


def api_key_for_provider(provider: str) -> str | None:
    """Use only the selected provider's key or the shared local override."""
    if provider == "gemini":
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    else:
        key = os.getenv("OPENAI_API_KEY")
    if key:
        return key
    current_provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    return os.getenv("LLM_API_KEY") if current_provider == provider else None


def load_local_env(path: Path | None = None) -> None:
    """Read simple local values without running shell code."""
    path = path or PROJECT_ROOT / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.strip(), value.strip()
        if not name.replace("_", "").isalnum():
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(name, value)


@dataclass(frozen=True)
class Settings:
    data_dir: Path = PROJECT_ROOT / "data"
    default_source: str = "live"
    provider: str = "gemini"
    model: str = GEMINI_MODEL
    endpoint: str = GEMINI_BASE_URL + "/models/" + GEMINI_MODEL + ":generateContent"
    temperature: float = 0.8
    max_completion_tokens: int = 120
    timeout_seconds: float = 20.0
    max_story_chars: int = 1000
    max_text_chars: int = 1000
    hint_schedule: tuple[str, ...] = HINT_TYPES

    @property
    def api_key_configured(self) -> bool:
        return bool(api_key_for_provider(self.provider))


def get_settings() -> Settings:
    load_local_env()
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    if provider not in {"gemini", "openai"}:
        raise ValueError("LLM_PROVIDER must be gemini or openai.")
    model = os.getenv("LLM_MODEL", GEMINI_MODEL if provider ==
                      "gemini" else "gpt-4.1-mini").strip()
    if not model:
        raise ValueError("LLM_MODEL must not be empty.")
    if provider == "gemini":
        base_url = os.getenv("LLM_BASE_URL", GEMINI_BASE_URL)
        default_endpoint = base_url.rstrip(
            "/") + "/models/" + quote(model, safe="") + ":generateContent"
    else:
        base_url = os.getenv("LLM_BASE_URL", os.getenv(
            "OPENAI_BASE_URL", "https://api.openai.com/v1"))
        default_endpoint = base_url.rstrip("/") + "/chat/completions"
    endpoint = os.getenv("LLM_ENDPOINT", default_endpoint).replace(
        "{model}", quote(model, safe=""))
    parsed = urlsplit(endpoint)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise ValueError("LLM_ENDPOINT must be an HTTP or HTTPS URL.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError(
            "LLM_ENDPOINT must not contain credentials, query parameters, or fragments.")
    source = os.getenv("COCREATIVE_DEFAULT_SOURCE", "live")
    if source not in {"mock", "live"}:
        raise ValueError("COCREATIVE_DEFAULT_SOURCE must be mock or live.")
    schedule = tuple(item.strip() for item in os.getenv(
        "COCREATIVE_HINT_ORDER", ",".join(HINT_TYPES)).split(","))
    if len(schedule) != 3 or set(schedule) != set(HINT_TYPES):
        raise ValueError(
            "COCREATIVE_HINT_ORDER must list sensory, emotion, and action once each.")
    settings = Settings(
        data_dir=Path(os.getenv("COCREATIVE_DATA_DIR", str(
            PROJECT_ROOT / "data"))).expanduser(),
        default_source=source,
        provider=provider,
        model=model,
        endpoint=endpoint,
        temperature=float(os.getenv("LLM_TEMPERATURE", "0.8")),
        max_completion_tokens=int(
            os.getenv("LLM_MAX_COMPLETION_TOKENS", "120")),
        timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "20")),
        max_story_chars=int(os.getenv("COCREATIVE_MAX_OPENING_CHARS", "1000")),
        max_text_chars=int(os.getenv("COCREATIVE_MAX_TEXT_CHARS", "1000")),
        hint_schedule=schedule,
    )
    if not 0 <= settings.temperature <= 2 or not 1 <= settings.max_completion_tokens <= 4096:
        raise ValueError(
            "Check LLM_TEMPERATURE and LLM_MAX_COMPLETION_TOKENS.")
    if not 0 < settings.timeout_seconds <= 120 or min(settings.max_story_chars, settings.max_text_chars) < 1:
        raise ValueError("Timeout and text limits must be positive.")
    return settings


def session_config(source: str, turn_count: int, *, settings: Settings | None = None) -> dict:
    """Freeze public settings when a session begins. Never include API keys."""
    settings = settings or get_settings()
    if source not in {"live", "mock"}:
        raise ValueError("Choose live or mock before starting.")
    # if turn_count not in TURN_COUNTS:
    #     raise ValueError("The demo supports 3 or 6 rounds.")
    if turn_count not in TURN_COUNTS:
        raise ValueError("The demo supports 3, 4, 5, or 6 rounds.")

    schedule = list(settings.hint_schedule)
    return {
        # "hint_schedule": list(settings.hint_schedule) * (turn_count // 3),
        "hint_schedule": [schedule[i % len(schedule)] for i in range(turn_count)],
        "planned_turn_count": turn_count,
        "generation_source": source,
        "provider": settings.provider if source == "live" else "mock",
        "model": settings.model if source == "live" else MOCK_MODEL,
        "generation_params": {
            "temperature": settings.temperature,
            "max_completion_tokens": settings.max_completion_tokens,
        },
        "endpoint": settings.endpoint if source == "live" else None,
        "timeout_seconds": settings.timeout_seconds,
        "app_version": APP_VERSION,
        "prompt_version": PROMPT_VERSION,
        "is_demo": True,
        "max_story_chars": settings.max_story_chars,
        "max_text_chars": settings.max_text_chars,
    }
