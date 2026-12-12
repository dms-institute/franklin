import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from physical_agent.cli import _studio_model, build_parser, run_cli
from physical_agent.hardware import studio_ai_mode as mode


@pytest.mark.parametrize("flag,port", [("--ollama", 11434), ("--lm-studio", 1234), ("--local-ai", 8000)])
def test_local_defaults(flag, port):
    args = build_parser().parse_args(["design-studio", flag, "my-model"])
    with _studio_model(args):
        assert mode.llm_status()["endpoint"] == f"http://127.0.0.1:{port}/v1"


@pytest.mark.parametrize("options", [
    ["--ollama", " "], ["--ai-port", "1"], ["--local-ai", "test", "--ai-port", "65536"],
    ["--ollama", "test", "--lm-studio", "test"],
])
def test_bad_options(options):
    assert run_cli(["design-studio", *options]) == 2


def test_ai_timeout_sets_and_restores_the_wait(monkeypatch):
    monkeypatch.delenv("FRANKLIN_LLM_TIMEOUT", raising=False)
    args = build_parser().parse_args(["design-studio", "--local-ai", "mine", "--ai-timeout", "300"])
    with _studio_model(args):
        assert os.environ["FRANKLIN_LLM_TIMEOUT"] == "300"
        assert mode._llm_timeout(60) == 300.0
    assert "FRANKLIN_LLM_TIMEOUT" not in os.environ


def test_without_ai_timeout_an_existing_wait_is_kept(monkeypatch):
    monkeypatch.setenv("FRANKLIN_LLM_TIMEOUT", "240")
    args = build_parser().parse_args(["design-studio", "--ollama", "qwen2.5:7b"])
    with _studio_model(args):
        assert mode._llm_timeout(60) == 240.0


@pytest.mark.parametrize("options", [
    ["--ai-timeout", "300"], ["--local-ai", "test", "--ai-timeout", "5"],
    ["--local-ai", "test", "--ai-timeout", "901"],
])
def test_bad_timeouts(options):
    assert run_cli(["design-studio", *options]) == 2


def test_local_chat(monkeypatch):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers.get("Authorization"), body["model"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"choices":[{"message":{"content":"Local reply"}}]}')

    monkeypatch.setenv("FRANKLIN_CHAT_PROVIDER", "codex")
    monkeypatch.setenv("FRANKLIN_LLM_API_KEY", "cloud")
    monkeypatch.delenv("FRANKLIN_LOCAL_API_KEY", raising=False)
    monkeypatch.setattr(mode, "_LLM_CALL_TIMES", [])
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            args = build_parser().parse_args([
                "design-studio", "--local-ai", "mine", "--ai-port", str(server.server_port)
            ])
            with _studio_model(args):
                assert mode._llm_comment("test", {})["text"] == "Local reply"
        finally:
            server.shutdown()
            thread.join()
    assert seen == [("/v1/chat/completions", None, "mine")]
    assert os.environ["FRANKLIN_LLM_API_KEY"] == "cloud"
    assert os.environ["FRANKLIN_CHAT_PROVIDER"] == "codex"
