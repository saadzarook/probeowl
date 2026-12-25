# Author: @SaadZarook
# owl demo, measured (#269; measure b of docs/v0.4.md): build the wheel from this checkout, install
# it cold as a user does, run `owl demo` with a home folder of its own, then the browser: open the
# address it prints and press Validate. No database, password, config folder or keychain entry is
# given to it. Counts every command and browser action, with machine time per segment, by the same
# rules as newcomer_first_run.sh, and prints the table. The target is at most 10 actions.
#
#     bash dev/measure/owl_demo.sh
#
# From a checkout with web/node_modules installed (the wheel build and the browser need it). Spare
# port 7994, and the demo's own 7881 and 7882 for its two APIs. The install is cold: its own uv
# tool and cache folders, deleted after.
set -u
REPO=$(cd "$(dirname "$0")/../.." && pwd)
PORT=7994
command -v uv >/dev/null || export PATH="$PATH:$(cygpath -u "${APPDATA:-}" 2>/dev/null)/Python/Python314/Scripts"
command -v uv >/dev/null || { echo "uv is not on PATH" >&2; exit 1; }
if netstat -an 2>/dev/null | grep -q "127.0.0.1:$PORT .*LISTEN"; then echo "port $PORT is busy" >&2; exit 1; fi

WORK=$(mktemp -d)
command -v cygpath >/dev/null && WORK=$(cygpath -m "$WORK")  # owl is a Windows program there
export UV_TOOL_DIR="$WORK/tools" UV_TOOL_BIN_DIR="$WORK/bin" UV_CACHE_DIR="$WORK/uv-cache"
PY=""
pids=()
stop() {
  for pid in ${pids[@]+"${pids[@]}"}; do
    win=$(cat "/proc/$pid/winpid" 2>/dev/null) && taskkill //F //T //PID "$win" >/dev/null 2>&1
    kill "$pid" 2>/dev/null
  done
  # Whatever still listens on the port is this run's owl demo: its folder can't go while it runs.
  powershell.exe -NoProfile -Command "Get-NetTCPConnection -State Listen -LocalPort $PORT -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id \$_.OwningProcess -Force -ErrorAction SilentlyContinue }" >/dev/null 2>&1
  rm -rf "$WORK"
}
trap stop EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
now() { date +%s.%N; }
since() { awk -v a="$1" -v b="$(now)" 'BEGIN { printf "%.1f", b - a }'; }

for port in 7881 7882; do
  if netstat -an 2>/dev/null | grep -q "127.0.0.1:$port .*LISTEN"; then echo "port $port is busy: is an owl demo running?" >&2; exit 1; fi
done

echo "== build the wheel from $(git -C "$REPO" rev-parse --short HEAD)"
(cd "$REPO/backend" && uv build --wheel -o "$WORK/dist" >"$WORK/build.log" 2>&1) || { tail -20 "$WORK/build.log"; fail "the wheel did not build"; }
WHEEL=$(ls "$WORK"/dist/*.whl)
# A development version names no single commit: name the commit too.
VERSION="$(basename "$WHEEL" | cut -d- -f2) (develop at $(git -C "$REPO" rev-parse --short HEAD))"

echo "== install $(basename "$WHEEL") (cold)"
t=$(now)
# A fresh resolution, as wheel_check.sh does: not uv.lock.
uv tool install --python 3.12 "$WHEEL" >"$WORK/install.log" 2>&1 || { cat "$WORK/install.log"; fail "uv tool install"; }
echo "{\"seconds\": $(since "$t")}" >"$WORK/install.json"
PY="$UV_TOOL_DIR/probeowl/Scripts/python.exe"; [ -x "$PY" ] || PY="$UV_TOOL_DIR/probeowl/bin/python"
OWL="$UV_TOOL_BIN_DIR/owl"; [ -x "$OWL.exe" ] && OWL="$OWL.exe"
"$OWL" --version || fail "owl --version"
# The first process starts after a fresh install are slow on Windows while antivirus checks the
# new files (docs/v0.2.md, "Startup after a fresh install"). As the newcomer scripts do, this lets
# them pass here, timed as their own row, so owl demo is timed at the same point after install.
echo "== first loads after install"
t=$(now)
for _ in 1 2 3; do
  "$PY" -I -c "import probeowl.cli.main, probeowl.api.app, uvicorn" || fail "owl's imports"
done
echo "{\"seconds\": $(since "$t")}" >"$WORK/settle.json"

echo "== owl demo"
mkdir -p "$WORK/empty" "$WORK/home"
t=$(now)
# Started directly, not in a subshell, so stop() reaches owl demo itself. What a person may have
# set for owl serve is left set to nothing of theirs: the demo reads none of it.
env -C "$WORK/empty" PROBEOWL_STORE_URL="sqlite:///$WORK/not-the-demos.db" PROBEOWL_CONFIG="$WORK/none" USERPROFILE="$WORK/home" HOME="$WORK/home" \
  "$OWL" demo --port "$PORT" >"$WORK/serve.log" 2>&1 &
pids+=($!)
for _ in $(seq 120); do
  curl -sf -o /dev/null "http://127.0.0.1:$PORT/api/applications" && break
  sleep 0.5
done
curl -sf -o /dev/null "http://127.0.0.1:$PORT/api/applications" || { tail -20 "$WORK/serve.log"; fail "owl demo did not answer"; }
echo "{\"seconds\": $(since "$t")}" >"$WORK/serve.json"

echo "== the browser, from the address to the first result"
(cd "$REPO/web" && PROBEOWL_LIVE_URL="http://127.0.0.1:$PORT" PROBEOWL_MEASURE_PATH=demo \
  PROBEOWL_MEASURE_OUT="$WORK/browser.json" \
  npx playwright test -c playwright.live.config.ts e2e-live/demo-path.spec.ts --reporter=line) \
  || { tail -30 "$WORK/serve.log"; fail "the browser path"; }
[ ! -e "$WORK/not-the-demos.db" ] || fail "owl demo wrote to the store PROBEOWL_STORE_URL names"

echo
"$PY" -I "$REPO/dev/measure/report.py" "$WORK" "$VERSION" demo
