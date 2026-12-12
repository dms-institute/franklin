"""FRANKLIN_LLM_TIMEOUT: a slow local model (~43 s just to read Studio's 10k-token prompt on a
desktop) needs longer than the waits built for hosted APIs. Unset, nothing changes."""
import io
import json
import os
import unittest
import urllib.request
from unittest import mock

from physical_agent.hardware import studio_ai_mode as ai


class LlmTimeoutTests(unittest.TestCase):
    def test_default_when_unset_or_bad(self):
        for value in (None, "", "soon", "-5"):
            env = {k: v for k, v in os.environ.items() if k != "FRANKLIN_LLM_TIMEOUT"}
            if value is not None:
                env["FRANKLIN_LLM_TIMEOUT"] = value
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(ai._llm_timeout(60), 60, value)

    def test_env_overrides_and_is_clamped(self):
        for value, want in (("300", 300.0), ("5", 10.0), ("99999", 900.0)):
            with mock.patch.dict(os.environ, {"FRANKLIN_LLM_TIMEOUT": value}):
                self.assertEqual(ai._llm_timeout(60), want, value)

    def test_completion_uses_it(self):
        seen = {}

        def fake_urlopen(request, timeout):
            seen["timeout"] = timeout
            return io.BytesIO(json.dumps({"choices": []}).encode())

        req = urllib.request.Request("http://127.0.0.1:1/v1/chat/completions", data=b"{}")
        env = {"FRANKLIN_LLM_TIMEOUT": "300"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(urllib.request, "urlopen", fake_urlopen):
            os.environ.pop("FRANKLIN_CHAT_PROVIDER", None)
            ai._completion(req, 60)
        self.assertEqual(seen["timeout"], 300.0)

    def test_local_provider_uses_it_and_stays_on_loopback_rules(self):
        """--ollama, --lm-studio, --local-ai (FRANKLIN_CHAT_PROVIDER=local): same wait, no proxy."""
        seen = {}

        class FakeOpener:
            def open(self, request, timeout):
                seen["timeout"] = timeout
                return io.BytesIO(json.dumps({"choices": []}).encode())

        def fake_build_opener(*handlers):
            seen["handlers"] = handlers
            return FakeOpener()

        req = urllib.request.Request("http://127.0.0.1:1/v1/chat/completions", data=b"{}")
        env = {"FRANKLIN_LLM_TIMEOUT": "300", "FRANKLIN_CHAT_PROVIDER": "local"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(urllib.request, "build_opener", fake_build_opener):
            ai._completion(req, 60)
        self.assertEqual(seen["timeout"], 300.0)
        self.assertTrue(any(isinstance(h, urllib.request.ProxyHandler) for h in seen["handlers"]))

    def test_local_provider_default_unchanged(self):
        seen = {}

        class FakeOpener:
            def open(self, request, timeout):
                seen["timeout"] = timeout
                return io.BytesIO(b"{}")

        req = urllib.request.Request("http://127.0.0.1:1/v1/chat/completions", data=b"{}")
        env = {k: v for k, v in os.environ.items() if k != "FRANKLIN_LLM_TIMEOUT"}
        env["FRANKLIN_CHAT_PROVIDER"] = "local"
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(urllib.request, "build_opener", lambda *h: FakeOpener()):
            ai._completion(req, 60)
        self.assertEqual(seen["timeout"], 60)


if __name__ == "__main__":
    unittest.main()
