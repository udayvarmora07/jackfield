"""Environment API keys follow the provider's endpoint, not the settings API.

``POST /api/ai/settings`` may point ``base_url`` at any https or loopback host,
so keys from the environment go only to the provider's default endpoint, or to
the one endpoint the operator names in ``SNECK_AI_ENV_KEY_ENDPOINT``.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sneck import ai, ai_settings, ai_transport  # noqa: E402

CUSTOM = "https://attacker.example/v1"


class _FailingOpener:
    """Records any attempted connection and fails the test if one happens."""

    def __init__(self):
        self.calls = []

    def open(self, request, timeout=None):
        self.calls.append(request)
        raise AssertionError("a connection was attempted")


class EnvKeyEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _configure(self, base_url=None, api_key=None):
        payload = {"provider": "openai", "model": "gpt-test"}
        if base_url:
            payload["base_url"] = base_url
        if api_key:
            payload["api_key"] = api_key
        ai.save_settings(self.data, payload)

    def _assert_no_leak(self, exc, *parts):
        from sneck.webapp import _error_payload

        body = json.dumps(_error_payload(400, exc))
        for text in (str(exc), repr(exc), body):
            for part in parts:
                self.assertNotIn(part, text)

    def _assert_refused_without_a_request(self, fake, *parts):
        failing = _FailingOpener()
        stderr = io.StringIO()
        with mock.patch.object(ai_transport, "_OPENER", failing), redirect_stderr(stderr), \
                self.assertRaises(ai.AiError) as caught:
            ai.test_connection(self.data)
        self.assertEqual(caught.exception.code, "ai-settings")
        self._assert_no_leak(caught.exception, fake, *parts)
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(failing.calls, [])
        return caught.exception

    def test_env_key_goes_to_the_provider_default_endpoint(self):
        self._configure()
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "sk-env-secret"}, clear=False):
            config = ai.resolve_config(self.data)
        self.assertEqual(config["key"], "sk-env-secret")

    def test_env_key_is_withheld_from_a_custom_endpoint(self):
        self._configure(base_url=CUSTOM)
        env = {"OPENAI_API_KEY": "sk-env-secret", ai_settings.ENV_KEY_ENDPOINT_VAR: ""}
        with mock.patch.dict("os.environ", env, clear=False):
            with self.assertRaises(ai.AiError) as ctx:
                ai.resolve_config(self.data)
            settings = ai.public_settings(self.data)
        message = str(ctx.exception)
        self.assertNotIn("sk-env-secret", message)
        self.assertIn(ai_settings.ENV_KEY_ENDPOINT_VAR, message)
        self.assertNotIn("env:", str(settings))

    def test_operator_opt_in_allows_exactly_that_endpoint(self):
        self._configure(base_url=CUSTOM)
        env = {"OPENAI_API_KEY": "sk-env-secret", ai_settings.ENV_KEY_ENDPOINT_VAR: CUSTOM + "/"}
        with mock.patch.dict("os.environ", env, clear=False):
            self.assertEqual(ai.resolve_config(self.data)["key"], "sk-env-secret")
        self._configure(base_url="https://other.example/v1")
        with mock.patch.dict("os.environ", env, clear=False):
            with self.assertRaises(ai.AiError):
                ai.resolve_config(self.data)

    def test_a_key_stored_for_the_custom_endpoint_still_works(self):
        self._configure(base_url=CUSTOM, api_key="sk-stored-for-custom-0001")
        env = {"OPENAI_API_KEY": "sk-env-secret", ai_settings.ENV_KEY_ENDPOINT_VAR: ""}
        with mock.patch.dict("os.environ", env, clear=False):
            self.assertEqual(ai.resolve_config(self.data)["key"], "sk-stored-for-custom-0001")

    def test_env_key_with_an_inner_line_break_is_refused(self):
        self._configure()
        fake = "sk-fake-LEAKPARTA1\nLEAKPARTB2"
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": fake}, clear=True):
            caught = self._assert_refused_without_a_request(fake, "LEAKPARTA1", "LEAKPARTB2")
            self.assertIn("OPENAI_API_KEY", str(caught))
            public = ai.public_settings(self.data)
        self.assertEqual(public["key_source"], "env:OPENAI_API_KEY")
        self.assertEqual(public["key_hint"], "")
        self._assert_no_leak(caught, "LEAKPARTA1", "LEAKPARTB2")

    def test_env_key_with_a_non_ascii_character_is_refused(self):
        self._configure()
        fake = "sk-fake-LEAKPARTA1…LEAKPARTB2"
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": fake}, clear=True):
            caught = self._assert_refused_without_a_request(fake, "LEAKPARTA1", "LEAKPARTB2")
            self.assertIn("OPENAI_API_KEY", str(caught))
            public = ai.public_settings(self.data)
        self.assertEqual(public["key_source"], "env:OPENAI_API_KEY")
        self.assertEqual(public["key_hint"], "")

    def test_a_bad_key_already_stored_on_disk_is_refused(self):
        fake = "sk-fake-STOREDPARTA1\nSTOREDPARTB2"
        settings = self.data / "ai" / "settings.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"provider": "openai", "model": "gpt-test", "api_key": fake}),
                            encoding="utf-8")
        with mock.patch.dict(os.environ, {}, clear=True):
            caught = self._assert_refused_without_a_request(fake, "STOREDPARTA1", "STOREDPARTB2")
            public = ai.public_settings(self.data)
        self.assertIn("AI settings", str(caught))
        self.assertEqual(public["key_source"], "settings")
        self.assertEqual(public["key_hint"], "")

    def test_a_typed_bad_key_is_refused_when_saved(self):
        for fake, parts in (
            ("sk-fake-TYPEDPARTA1…TYPEDPARTB2", ("TYPEDPARTA1", "TYPEDPARTB2")),
            ("sk-fake-TYPEDPARTA1\x7fTYPEDPARTB2", ("TYPEDPARTA1", "TYPEDPARTB2")),
        ):
            with self.subTest(fake=parts):
                stderr = io.StringIO()
                with redirect_stderr(stderr), self.assertRaises(ai.AiError) as caught:
                    ai.save_settings(self.data, {"provider": "openai", "model": "gpt-test",
                                                 "api_key": fake})
                self.assertEqual(caught.exception.code, "ai-settings")
                self._assert_no_leak(caught.exception, fake, *parts)
                self.assertEqual(stderr.getvalue(), "")
                stored = self.data / "ai" / "settings.json"
                if stored.exists():
                    for part in parts:
                        self.assertNotIn(part, stored.read_text(encoding="utf-8"))
                public = ai.public_settings(self.data)
                self.assertEqual(public["key_source"], "none")


if __name__ == "__main__":
    unittest.main()
