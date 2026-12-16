#!/bin/sh
set -eu
cd "$(dirname "$0")"
private=""
if [ "${1:-}" = "--private" ]; then
  # No cloud AI: clear provider settings and skip the embedded Claude Code terminal.
  private=1
  shift
  unset FRANKLIN_CHAT_PROVIDER FRANKLIN_LLM_URL FRANKLIN_LLM_MODEL FRANKLIN_LLM_API_KEY
  case "${1:-}" in
    ""|--ollama|--lm-studio) ;;
    *) echo "Usage: sh start-local.sh --private [--ollama MODEL | --lm-studio MODEL]" >&2; exit 1 ;;
  esac
fi
case "${1:-}" in
  --claude) export FRANKLIN_CHAT_PROVIDER=claude-code ;;
  --chatgpt)
    command -v codex >/dev/null || { echo "Install the OpenAI Codex CLI, then run codex login." >&2; exit 1; }
    codex login status || { echo "Run codex login and choose ChatGPT." >&2; exit 1; }
    export FRANKLIN_CHAT_PROVIDER=codex
    ;;
  --ollama|--lm-studio)
    [ -n "${2:-}" ] || { echo "Supply the ID of a loaded tool-capable model." >&2; exit 1; }
    if [ "$1" = "--ollama" ]; then port=11434; else port=1234; fi
    unset FRANKLIN_LLM_API_KEY
    export FRANKLIN_CHAT_PROVIDER=local FRANKLIN_LLM_URL="http://127.0.0.1:$port/v1" FRANKLIN_LLM_MODEL="$2"
    ;;
  "")
    if [ -z "$private" ] && [ -z "${FRANKLIN_CHAT_PROVIDER:-}" ] && [ -z "${FRANKLIN_LLM_URL:-}" ] &&
       command -v claude >/dev/null; then
      export FRANKLIN_CHAT_PROVIDER=claude-code
    fi
    ;;
  *) echo "Usage: sh start-local.sh [--private] [--claude | --chatgpt | --ollama MODEL | --lm-studio MODEL]" >&2; exit 1 ;;
esac
if [ ! -x .venv/bin/python ]; then
  uv venv --python 3.12
fi
uv pip install --python .venv/bin/python -e '.[agent,cad,simulation]' 'terminado>=0.18,<0.19'
if [ -n "$private" ]; then
  exec .venv/bin/python -c "from physical_agent.harness_gate import get_and_acknowledge; get_and_acknowledge(); from physical_agent.cli import main; main()" \
    --workspace . design-studio --host 127.0.0.1 --port 8788 --empty
fi
exec .venv/bin/python claude-gui.py
