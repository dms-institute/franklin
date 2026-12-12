# Connect your own AI to Franklin Design Studio

Run Franklin and your model server on the same computer. The model receives
your prompt and design context. Choose a locally hosted model and check your
server's logging and cloud forwarding settings before sharing private designs.
Franklin sends chat requests to `127.0.0.1` and skips proxies and redirects
in this mode. Model output is provisional. Review proposals before applying them.

## 1. Prepare Franklin

From the repository root with Python 3.12+ in an activated virtual environment,
run these commands in Bash or Zsh.

```bash
python3 -m pip install -e ".[dev]"
python3 -c 'from physical_agent.harness_gate import harness_instructions_payload as p; print(p()["instructions"])'
```

Read the operating rules. To acknowledge them for this shell, run

```bash
export FRANKLIN_HARNESS_ACK=$(python3 -c 'from physical_agent.harness_gate import harness_instructions_payload as p; print(p()["content_sha256"])')
```

If the rules change, read them again before renewing the acknowledgment.

## 2. Choose one model server

Keep the server running while you use Studio. Replace the example model name
with the exact ID served by your installation. For design proposals, choose a
model and server that support OpenAI-style function calling and tool choice.

### Ollama

Start Ollama (or run `ollama serve` in another terminal). Run `ollama list`
to see installed models. If you need an example model, download it first with
`ollama pull qwen2.5:7b`. Then launch Franklin in the prepared shell.

```bash
python3 -m physical_agent design-studio --ollama qwen2.5:7b
```

### LM Studio

Load a model, start the local server in the Developer panel and copy the model
identifier. The default port Franklin uses is 1234.

```bash
curl http://127.0.0.1:1234/v1/models
python3 -m physical_agent design-studio --lm-studio "your-model-id"
```

### Your own server

Serve `POST /v1/chat/completions` with non-streaming OpenAI-compatible
responses. The default port for `--local-ai` is 8000. For a server on 8080 use

```bash
python3 -m physical_agent design-studio --local-ai "your-model-id" --ai-port 8080
```

All three options accept `--ai-port`. The separate `--port` flag controls
Studio itself. A large model on a desktop can take minutes to answer Studio's
prompt; give it longer with `--ai-timeout SECONDS` (10 to 900), for example
`--ai-timeout 300`. Without it Studio keeps its usual wait. If your server
requires a bearer token, set `FRANKLIN_LOCAL_API_KEY` in the launching
environment. Franklin ignores
`FRANKLIN_LLM_API_KEY` and existing CLI provider selections during this launch.

## 3. Verify the connection

Open [Studio status](http://127.0.0.1:8788/api/ai-mode/status) and check
`model` and `endpoint`. Configured means Franklin selected those settings.
To verify inference, open [Studio](http://127.0.0.1:8788), use AI mode to
propose a linear slide with 100 mm travel, and check your model server log
for a successful request to `/v1/chat/completions`. Franklin can produce
offline proposals even when the server fails.

- **Connection refused** — Start the server and check its port and IPv4 binding.
- **401** — Check the local token and restart Studio.
- **404 or unknown model** — Check the server's model ID and API path.
- **Tool errors** — Enable function calling or switch to a tool-capable model.
- **Timeout** — Raise `--ai-timeout`, preload the model or try a smaller one.

Stop Studio with Ctrl+C. Launch without the local flags to restore your usual
provider settings. Franklin leaves your model server running.
