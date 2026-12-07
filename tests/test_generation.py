import json
from http.client import IncompleteRead
import os
import unittest
from unittest.mock import patch
from urllib import error

from config import DEMO_OPENING, HINT_TYPES, Settings, get_settings, session_config
from generation import GenerationError, MOCK_HINTS, build_messages, generate_hint, validate_hint


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.mock_config = session_config("mock", 3, settings=Settings())
        self.live_config = session_config("live", 6, settings=Settings())

    def test_all_mock_hints_are_valid_and_unique(self):
        for hint_type in HINT_TYPES:
            previous = []
            for expected in MOCK_HINTS[hint_type]:
                result = generate_hint(DEMO_OPENING, hint_type, previous, self.mock_config)
                self.assertEqual(expected, result["hint_text"])
                self.assertGreaterEqual(result["request_latency_seconds"], 0)
                previous.append(result["hint_text"])
            with self.assertRaises(GenerationError):
                generate_hint(DEMO_OPENING, hint_type, previous, self.mock_config)

    def test_session_config_has_no_credentials_and_freezes_schedule(self):
        self.assertEqual(self.live_config["hint_schedule"], list(HINT_TYPES) * 2)
        self.assertTrue(self.live_config["is_demo"])
        self.assertNotIn("key", json.dumps(self.live_config).lower())
        self.assertEqual(self.mock_config["model"], "offline-hints-v1")

    def test_rejects_bad_type_length_format_and_duplicates(self):
        cases = [
            {"hint_type": "emotion", "hint_text": "a quiet sound"},
            {"hint_type": "sensory", "hint_text": ""},
            {"hint_type": "sensory", "hint_text": "too short"},
            {"hint_type": "sensory", "hint_text": "The captain opens the door."},
            {"hint_type": "sensory", "hint_text": "a quiet sound\na dark shape"},
            {"hint_type": "sensory", "hint_text": "1. a quiet sound"},
            {"hint_type": "sensory", "hint_text": "a quiet 声音"},
            {"hint_type": "sensory", "hint_text": "hint a quiet sound"},
            {"hint_type": "sensory", "hint_text": "A QUIET SOUND"},
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                validate_hint(case, "sensory", ["a quiet sound"])

    def test_prompt_separates_story_and_replaced_hints(self):
        story = DEMO_OPENING + " The captain stopped the engine."
        messages = build_messages(story, "emotion", ["a sudden feeling of guilt"])
        user = json.loads(messages[1]["content"])
        self.assertEqual(user["committed_story"], story)
        self.assertNotIn("guilt", user["committed_story"])
        self.assertIn("NOT events in the story", messages[0]["content"])

    def test_missing_key_never_calls_live_or_falls_back(self):
        with patch.dict(os.environ, {}, clear=True), patch("generation._call_live") as call:
            with self.assertRaisesRegex(GenerationError, "not configured"):
                generate_hint(DEMO_OPENING, "sensory", [], self.live_config)
            call.assert_not_called()

    def test_one_validation_retry_then_success(self):
        results = [{"hint_type": "sensory", "hint_text": "bad"}, {"hint_type": "sensory", "hint_text": "a quiet sound"}]
        with patch.dict(os.environ, {"LLM_API_KEY": "test-secret"}, clear=True), patch("generation._call_live", side_effect=results) as call:
            result = generate_hint(DEMO_OPENING, "sensory", [], self.live_config)
            self.assertEqual(result["hint_text"], "a quiet sound")
            self.assertEqual(call.call_count, 2)

    def test_network_failure_is_bounded_and_safe(self):
        with patch.dict(os.environ, {"LLM_API_KEY": "test-secret"}, clear=True), patch("generation._call_live", side_effect=error.URLError("test-secret")) as call:
            with self.assertRaises(GenerationError) as caught:
                generate_hint(DEMO_OPENING, "sensory", [], self.live_config)
            self.assertEqual(call.call_count, 2)
            self.assertNotIn("test-secret", str(caught.exception))

    def test_truncated_http_response_is_bounded_and_safe(self):
        class TruncatedResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, limit):
                raise IncompleteRead(b'{"test-secret":', 50)

        previous = ["a quiet sound"]
        with patch.dict(os.environ, {"LLM_API_KEY": "test-secret"}, clear=True), patch("generation.request.urlopen", return_value=TruncatedResponse()) as transport:
            with self.assertRaises(GenerationError) as caught:
                generate_hint(DEMO_OPENING, "sensory", previous, self.live_config)
            self.assertEqual(transport.call_count, 2)
            self.assertIn("Please retry", str(caught.exception))
            self.assertNotIn("test-secret", str(caught.exception))
            self.assertEqual(previous, ["a quiet sound"])

    def test_gemini_http_payload_and_json_response(self):
        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, limit):
                content = json.dumps({"hint_type": "sensory", "hint_text": "a quiet sound"})
                return json.dumps({"candidates": [{
                    "finishReason": "STOP", "content": {"parts": [
                        {"thought": True, "text": "This must never be shown."},
                        {"text": content},
                    ]},
                }]}).encode()

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-secret"}, clear=True), patch("generation.request.urlopen", return_value=FakeResponse()) as transport:
            result = generate_hint(DEMO_OPENING, "sensory", [], self.live_config)
            req = transport.call_args.args[0]
            payload = json.loads(req.data)
            self.assertEqual(req.full_url, self.live_config["endpoint"])
            self.assertIn("/models/gemini-3.1-flash-lite:generateContent", req.full_url)
            self.assertNotIn("test-secret", req.full_url)
            self.assertNotIn("Authorization", req.headers)
            self.assertEqual(payload["generationConfig"]["temperature"], self.live_config["generation_params"]["temperature"])
            self.assertEqual(payload["generationConfig"]["maxOutputTokens"], 120)
            self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")
            self.assertIn("NOT events in the story", payload["systemInstruction"]["parts"][0]["text"])
            user = json.loads(payload["contents"][0]["parts"][0]["text"])
            self.assertEqual(user["committed_story"], DEMO_OPENING)
            self.assertEqual(result["hint_text"], "a quiet sound")
            self.assertEqual(req.get_header("X-goog-api-key"), "test-secret")

    def test_gemini_defaults_and_environment_model_override(self):
        with patch("config.load_local_env"), patch.dict(os.environ, {}, clear=True):
            settings = get_settings()
            self.assertEqual(settings.default_source, "live")
            self.assertEqual(settings.provider, "gemini")
            self.assertEqual(settings.model, "gemini-3.1-flash-lite")
            self.assertFalse(settings.api_key_configured)
        with patch("config.load_local_env"), patch.dict(os.environ, {
            "LLM_MODEL": "gemini-custom", "GEMINI_API_KEY": "gemini-secret",
        }, clear=True):
            settings = get_settings()
            self.assertEqual(settings.model, "gemini-custom")
            self.assertTrue(settings.endpoint.endswith("/models/gemini-custom:generateContent"))
            self.assertTrue(settings.api_key_configured)
            frozen = session_config("live", 3, settings=settings)
        with patch.dict(os.environ, {"LLM_MODEL": "gemini-other"}):
            self.assertEqual(frozen["model"], "gemini-custom")
            self.assertNotIn("gemini-secret", json.dumps(frozen))

    def test_endpoint_template_and_unsafe_endpoint_validation(self):
        with patch("config.load_local_env"), patch.dict(os.environ, {
            "LLM_MODEL": "gemini-custom",
            "LLM_ENDPOINT": "https://example.test/models/{model}:generateContent",
        }, clear=True):
            self.assertEqual(get_settings().endpoint, "https://example.test/models/gemini-custom:generateContent")
        for endpoint in ("https://example.test/api?key=secret", "https://user:secret@example.test/api"):
            with self.subTest(endpoint=endpoint), patch("config.load_local_env"), patch.dict(os.environ, {"LLM_ENDPOINT": endpoint}, clear=True):
                with self.assertRaises(ValueError):
                    get_settings()

    def test_provider_keys_are_not_used_for_the_other_service(self):
        old_config = session_config("live", 3, settings=Settings(
            provider="openai", model="gpt-4.1-mini", endpoint="https://api.openai.com/v1/chat/completions",
        ))
        for config, environment in (
            (self.live_config, {"OPENAI_API_KEY": "openai-secret"}),
            (old_config, {"GEMINI_API_KEY": "gemini-secret", "GOOGLE_API_KEY": "google-secret"}),
            (old_config, {"LLM_PROVIDER": "gemini", "LLM_API_KEY": "gemini-secret"}),
            (self.live_config, {"LLM_PROVIDER": "openai", "LLM_API_KEY": "openai-secret"}),
        ):
            with self.subTest(provider=config["provider"]), patch.dict(os.environ, environment, clear=True), patch("generation.request.urlopen") as transport:
                with self.assertRaisesRegex(GenerationError, "not configured"):
                    generate_hint(DEMO_OPENING, "sensory", [], config)
                transport.assert_not_called()

    def test_saved_openai_config_keeps_its_protocol(self):
        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, limit):
                return json.dumps({"choices": [{"message": {"content": json.dumps({"hint_type": "sensory", "hint_text": "a quiet sound"})}}]}).encode()

        old_config = session_config("live", 3, settings=Settings(
            provider="openai", model="gpt-4.1-mini", endpoint="https://api.openai.com/v1/chat/completions",
        ))
        with patch.dict(os.environ, {"OPENAI_API_KEY": "openai-secret", "GEMINI_API_KEY": "gemini-secret", "LLM_PROVIDER": "gemini"}, clear=True), patch("generation.request.urlopen", return_value=FakeResponse()) as transport:
            result = generate_hint(DEMO_OPENING, "sensory", [], old_config)
            req = transport.call_args.args[0]
            payload = json.loads(req.data)
            self.assertEqual(req.full_url, old_config["endpoint"])
            self.assertEqual(payload["model"], "gpt-4.1-mini")
            self.assertEqual(req.get_header("Authorization"), "Bearer openai-secret")
            self.assertIsNone(req.get_header("X-goog-api-key"))
            self.assertEqual(result["hint_text"], "a quiet sound")

    def test_gemini_blocked_or_truncated_output_is_not_displayed(self):
        class FakeResponse:
            def __init__(self, envelope):
                self.envelope = envelope
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, limit):
                return json.dumps(self.envelope).encode()

        for envelope in (
            {"candidates": [], "promptFeedback": {"blockReason": "SAFETY"}},
            {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": '{"hint_text":'}]}}]},
        ):
            with self.subTest(envelope=envelope), patch.dict(os.environ, {"GEMINI_API_KEY": "gemini-secret"}, clear=True), patch("generation.request.urlopen", return_value=FakeResponse(envelope)) as transport:
                with self.assertRaises(GenerationError):
                    generate_hint(DEMO_OPENING, "sensory", [], self.live_config)
                self.assertEqual(transport.call_count, 2)


if __name__ == "__main__":
    unittest.main()
