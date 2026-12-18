#!/usr/bin/env bash
# Invoked over temporary Lightsail SSH to deploy a tested commit from DMSI Git.
set -Eeuo pipefail
umask 027

sha="${1:?Pass the tested DMSI Git commit SHA}"
mode="${2:-deploy}"
[[ "$mode" == deploy || "$mode" == stage-only ]] || exit 2
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid commit SHA" >&2; exit 2; }
base=/opt/physide-releases
oldroot=/opt/physide
service=physide-studio.service
state=/var/lib/physide/studio
unit=/etc/systemd/system/physide-studio.service
dropdir=/etc/systemd/system/physide-studio.service.d
override="$dropdir/90-github-release.conf"
repository=https://git.dmsinstitute.org/DMSI/franklin.git

# The first cutover requires an explicit migration review: the existing server
# has code not represented in the public repository.
if [[ "$mode" == deploy ]]; then
sudo test -f /etc/physide/github-deploy-approved || {
    echo "Initial source migration has not been approved; no production changes made." >&2
    exit 1
}
fi
sudo install -d -o ubuntu -g ubuntu -m 0750 "$base"
exec 9>"$base/.deploy.lock"
flock -n 9 || { echo "Another PhysIDE deployment is running"; exit 1; }

# Each venv stays at its original absolute path. Never overwrite the legacy
# source tree or copy its secrets / data into a release.
release="$(mktemp -d "$base/$sha.XXXXXXXX")"
chmod 0750 "$release"
tmp="$(mktemp -d)"
stagepid=""
switched=0
stopped=0
had_override=0
cleanup() {
    local status=$?
    trap - EXIT
    if [[ -n "$stagepid" ]]; then kill "$stagepid" 2>/dev/null || true; wait "$stagepid" 2>/dev/null || true; fi
    if ((status != 0 && (switched || stopped))); then
        echo "Deployment failed; restoring previous service configuration."
        if ((switched)); then
            if ((had_override)); then
                sudo install -m 0644 "$tmp/previous.conf" "$override"
            else
                sudo rm -f "$override"
            fi
            sudo systemctl daemon-reload
        fi
        sudo systemctl restart "$service" || echo "ROLLBACK RESTART FAILED — manual recovery required" >&2
        sudo systemctl is-active "$service" || true
    fi
    rm -rf "$tmp"
    exit "$status"
}
trap cleanup EXIT

git init --quiet "$release"
git -C "$release" remote add origin "$repository"
git -C "$release" fetch --quiet --depth=1 origin "$sha"
git -C "$release" checkout --quiet --detach FETCH_HEAD
[[ "$(git -C "$release" rev-parse HEAD)" == "$sha" ]] || {
    echo "main has advanced; refusing to deploy a different commit" >&2; exit 1;
}
# Private optional source stays on the host. Copy only missing regular package
# source/data files, never overwrite public GitHub files or copy credentials.
# The legacy installation is retained as the private source baseline.
python3 - "$oldroot" "$release" <<'PY'
import pathlib, shutil, sys
old, new = map(pathlib.Path, sys.argv[1:])
for module in ("bio", "nano"):
    rel = pathlib.Path("modules") / module / ("franklin_" + module)
    source, target = old / rel, new / rel
    count = 0
    for p in source.rglob("*"):
        parts = p.relative_to(source).parts
        if any(x.startswith(".") or x == "__pycache__" for x in parts):
            continue
        if p.is_symlink() or not p.is_file() or p.suffix not in {".py", ".md", ".json", ".toml", ".yaml", ".yml", ".csv", ".txt"}:
            continue
        if any(x.is_symlink() for x in p.parents if source in x.parents or x == source):
            continue
        dest = target.joinpath(*parts)
        if dest.exists():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dest)
        dest.chmod(0o600)
        count += 1
    print(f"Retained {count} host-only {module} package files")
PY
for module in bio/franklin_bio nano/franklin_nano neuro/franklin_neuro interface/franklin_interface; do
    test -f "$release/modules/$module/__init__.py" || {
        echo "Required repository module missing: $module" >&2; exit 1;
    }
done
python3.12 -m venv "$tmp/bootstrap"
"$tmp/bootstrap/bin/pip" install --quiet uv==0.13.13
(
    cd "$release"
    "$tmp/bootstrap/bin/uv" sync --locked --python /usr/bin/python3.12 --no-dev \
        --extra dev --extra simulation --extra nano --extra bio --extra neuro --extra interface
    "$tmp/bootstrap/bin/uv" pip install --python "$release/.venv/bin/python" --no-deps pillow==13.0.0
    "$release/.venv/bin/python" -m physical_agent --help >/dev/null
)

# Verify the tests whose imports require the local private package overlay.
# Do not copy their raw output into public CI logs.
mkdir -m 0700 "$tmp/test-home"
(
    cd "$release"
    exec env -i HOME="$tmp/test-home" PATH=/usr/bin:/bin PYTHONPATH="$release/src:$release/modules/bio:$release/modules/nano:$release/modules/neuro:$release/modules/interface" \
        nice -n 10 "$release/.venv/bin/python" -m pytest -q \
        tests/unit/test_bio_scale_layers.py tests/unit/test_bio_v05.py \
        tests/unit/test_bio_whole_cell.py tests/unit/test_nano_coupling.py \
        tests/unit/test_nano_molecular.py tests/unit/test_nano_reduced_and_surrogate.py
) >"$tmp/private-tests.log" 2>&1 || {
    echo "Host-only test gate failed; production untouched." >&2
    grep -E '^[= ]*[0-9]+ (failed|passed|error|skipped)' "$tmp/private-tests.log" | tail -1 || true
    exit 1
}
echo "Host-only test gate passed."

# Launch the staged release with disposable state and no production credentials.
# The current host uses 8788; 18788 is only a local smoke-test port.
mkdir "$tmp/workspace"
(
    cd "$tmp/workspace"
    exec env -i HOME="$tmp" PATH=/usr/bin:/bin FRANKLIN_STUDIO_PROFILE=demo \
        "$release/.venv/bin/python" -c '
import runpy
from physical_agent.harness_gate import get_and_acknowledge
get_and_acknowledge()
runpy.run_module("physical_agent", run_name="__main__", alter_sys=True)
' --workspace "$tmp/workspace" \
        design-studio --port 18788 --host 127.0.0.1 --no-browser --empty
) >"$tmp/stage.log" 2>&1 &
stagepid=$!
healthy=0
for attempt in {1..30}; do
    kill -0 "$stagepid" 2>/dev/null || break
    if [[ "$(curl -s --max-time 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:18788/drones || true)" == 200 ]]; then healthy=1; break; fi
    sleep 1
done
((healthy)) || {
    echo "Staged Studio failed health check; production untouched." >&2
    echo "Stage process status: $(kill -0 "$stagepid" 2>/dev/null && echo running || echo exited)"
    echo "Local stage route HTTP: $(curl -s --max-time 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:18788/drones || true)"
    python3 - "$tmp/stage.log" <<'PY'
import pathlib,re,sys
data=pathlib.Path(sys.argv[1]).read_text(errors="replace")
types=sorted(set(re.findall(r"(?m)^([A-Za-z][A-Za-z0-9_]*(?:Error|Exception)):",data)))
print("Startup exception classes:",types)
PY
    exit 1
}
curl -fsS -H 'Host: auto.physide.org' http://127.0.0.1:18788/ >"$tmp/auto.html"
grep -q '<h1>Franklin Auto</h1>' "$tmp/auto.html"
curl -fsS -H 'Host: auto.physide.org' -H 'Content-Type: application/json' \
    --data '{"air_density_kg_m3":1.2,"max_airspeed_m_s":20,"configurations":[{"drag_coefficient":0.3,"frontal_area_m2":2}]}' \
    http://127.0.0.1:18788/api/classical/drag >"$tmp/drag.json"
python3 - "$tmp/drag.json" <<'PYTHON'
import json, sys
with open(sys.argv[1]) as report:
    assert json.load(report)["rows"][-1]["loads"][0]["drag_n"] == 144
PYTHON
kill "$stagepid"; wait "$stagepid" 2>/dev/null || true; stagepid=""
if [[ "$mode" == stage-only ]]; then
    echo "Staged release passed; no production service changes made."
    exit 0
fi

# Reject unexpected service changes. Only override the executable prefix;
# existing arguments, service identity, environment file and state stay in place.
dropins="$(systemctl show "$service" -p DropInPaths --value)"
[[ -z "$dropins" || "$dropins" == "$override" ]] || {
    echo "Unexpected systemd drop-in configuration; refusing to override" >&2; exit 1;
}
sudo python3 - "$unit" "$release" >"$tmp/next.conf" <<'PY'
import pathlib, sys
lines = pathlib.Path(sys.argv[1]).read_text().splitlines()
starts = [x for x in lines if x.startswith("ExecStart=")]
prefix = "ExecStart=/opt/physide/.venv/bin/python "
if len(starts) != 1 or not starts[0].startswith(prefix):
    raise SystemExit("Unexpected original service ExecStart; no deployment")
print("[Service]\nExecStart=\nExecStart=" + sys.argv[2] + "/.venv/bin/python " + starts[0][len(prefix):])
PY
if sudo test -f "$override"; then
    sudo cp "$override" "$tmp/previous.conf"
    had_override=1
fi
[[ "$(git ls-remote "$repository" refs/heads/main | cut -f1)" == "$sha" ]] || {
    echo "main changed during build; refusing stale deployment" >&2; exit 1;
}

# Take a consistent backup while the service is stopped. Do not overwrite any
# new data on rollback; the snapshot is retained for explicit recovery.
sudo install -d -m 0700 "$base/backups"
stopped=1
sudo systemctl stop "$service"
sudo tar -czf "$base/backups/$(basename "$release").tar.gz" -C "$(dirname "$state")" "$(basename "$state")"
sudo install -d -m 0755 "$dropdir"
switched=1
sudo install -m 0644 "$tmp/next.conf" "$override"
sudo systemctl daemon-reload
sudo systemctl start "$service"

healthy=0
for attempt in {1..30}; do
    if sudo systemctl is-active --quiet "$service" && [[ "$(curl -s --max-time 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:8788/drones || true)" == 200 ]]; then healthy=1; break; fi
    sleep 1
done
((healthy)) || { echo "Production health check failed" >&2; exit 1; }
# Also confirm the public route through the existing Cloudflare tunnel.
curl -fsSL --max-time 15 -o /dev/null https://physide.org/drones
echo "Successfully deployed and verified $sha"
stopped=0
switched=0
