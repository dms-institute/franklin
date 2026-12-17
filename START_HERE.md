# Start here: Franklin

Franklin is DMSI's deterministic, agent-native physical engineering platform and the engine behind [PhysIDE](https://physide.org). Agents propose designs, mechanisms and equations; deterministic verifiers decide. Unknown engineering data stays `missing` or `estimated`, and `physical_validation` stays `false` until real hardware is measured.

## Setup

Requires Python 3.12+.

```bash
pip install -e ".[dev]"          # or: uv sync
python3 -m physical_agent --help
make test                        # runs pytest
python3 -m physical_agent design-studio     # local Design Studio
python3 -m physical_agent discover --benchmark all
```

To use a local model, see [docs/local-ai.md](docs/local-ai.md). The printer-axis benchmark (`make benchmark`, `pa benchmark benchmarks/printer_axis/scenario.json`) is described in the README.

## Read in

- [README.md](README.md): capabilities and quick start.
- [AGENTS.md](AGENTS.md): rules for coding agents and contributors.
- [docs/development.md](docs/development.md), [docs/status.md](docs/status.md), [docs/decisions.md](docs/decisions.md): how to work, current state and why things are the way they are.
- [docs/robot-spec.md](docs/robot-spec.md) and [docs/hardware-repository-spec.md](docs/hardware-repository-spec.md): the robotics roadmap and package format.

Code lives in `src/physical_agent/` (`hardware/`, `fel/`, `model_discovery/`, `relational_motifs/`); tests are in `tests/unit` and `tests/integration`.

## Good first tasks

1. Add a component record under `components/` for a real off-the-shelf part, with sources for each value, and a validation test (`pa validate-component`).
2. Add a Model Discovery benchmark case with a known ground-truth equation and check it is recovered (or correctly reported as a failure).
3. Improve test coverage in an under-tested module of `src/physical_agent/hardware/`.
4. Pick a design-target item from [docs/robot-spec.md](docs/robot-spec.md) and add the missing estimate or verification gate, keeping `physical_validation: false`.
5. Fix a docs gap: a command in the README or docs that no longer matches the CLI.

## How to contribute

1. Create a branch from `main` (for example `fix/short-description`).
2. Keep each change small and focused on one thing.
3. Run the checks listed above before you push.
4. Open a pull request against `main` on [DMSI Git](https://git.dmsinstitute.org/DMSI) and describe what changed and how you checked it.
5. For code, add or update tests in `tests/`; for performance or engineering claims, include the benchmark command and its output. Never mark data as measured unless it was.

## Who to ask

David (DMSI). Open an issue on DMSI Git for questions, or mention it in your pull request.
