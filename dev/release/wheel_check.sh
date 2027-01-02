# Author: @SaadZarook
# The release check for the wheel as users install it: build it, `uv tool install` it into a clean
# tool environment (a fresh resolution, not uv.lock), then run owl init end to end for two cases
# (UAT only with no Production; prod and uat), owl --version, owl check, owl serve's first page, and
# owl demo to its first result (backend/ci/demo_exit_check.py). Before installing, it checks what
# PyPI will show for the wheel: twine check --strict, and dev/release/pypi_page.py.
#
#     bash dev/release/wheel_check.sh [port]      from a checkout; port defaults to 7992
#
# It found #248: uv resolved Typer 0.29, newer than the lock, and owl init crashed. owl init saves
# to this machine's system keychain, as a user's does, but only probeowl_test_* entries, which
# init_answers.py removes before and after. On Linux that needs Secret Service: dev/ci/keychain.sh.
set -u
REPO=$(cd "$(dirname "$0")/../.." && pwd)
PORT=${1:-7992}
# The Python the wheel is installed on: 3.12 unless CI names a newer one (#341).
PYTHON=${PROBEOWL_WHEEL_PYTHON:-3.12}
command -v uv >/dev/null || export PATH="$PATH:$(cygpath -u "${APPDATA:-}" 2>/dev/null)/Python/Python314/Scripts"
command -v uv >/dev/null || { echo "uv is not on PATH" >&2; exit 1; }
if netstat -an 2>/dev/null | grep -q "127.0.0.1:$PORT .*LISTEN"; then echo "port $PORT is busy" >&2; exit 1; fi

WORK=$(mktemp -d)
command -v cygpath >/dev/null && WORK=$(cygpath -m "$WORK")  # owl is a Windows program there
export UV_TOOL_DIR="$WORK/tools" UV_TOOL_BIN_DIR="$WORK/bin"
pids=()
stop() {
  for pid in ${pids[@]+"${pids[@]}"}; do
    win=$(cat "/proc/$pid/winpid" 2>/dev/null) && taskkill //F //T //PID "$win" >/dev/null 2>&1
    kill "$pid" 2>/dev/null
  done
  # A server takes a moment to go. The check run again straight after, as CI does for each newer
  # Python, needs both ports: wait until nothing listens on them (#341).
  for _ in $(seq 30); do
    netstat -an 2>/dev/null | grep -qE "127\.0\.0\.1:($PORT|$((PORT + 1))) .*LISTEN" || break
    sleep 0.5
  done
}
trap stop EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

echo "== build"
(cd "$REPO/backend" && uv build --wheel -o "$WORK/dist" >"$WORK/build.log" 2>&1) || { tail -20 "$WORK/build.log"; fail "the wheel did not build"; }
WHEEL=$(ls "$WORK"/dist/*.whl)

echo "== the PyPI page: the description renders, and it has its links, classifiers and no email (#340)"
# twine is what PyPI's own upload runs: --strict fails on a warning, such as Markdown it can't render.
(cd "$REPO/backend" && uv run --quiet twine check --strict "$WHEEL") || fail "twine check --strict"
(cd "$REPO/backend" && uv run --quiet python -I "$REPO/dev/release/pypi_page.py" "$WHEEL") || fail "the PyPI page"

echo "== uv tool install on Python $PYTHON (fresh resolution)"
# Exactly as a user gets it.
uv tool install --python "$PYTHON" "$WHEEL" >"$WORK/install.log" 2>&1 || { cat "$WORK/install.log"; fail "uv tool install"; }
TOOL="$UV_TOOL_DIR/probeowl"
PY="$TOOL/Scripts/python.exe"; [ -x "$PY" ] || PY="$TOOL/bin/python"
# uv takes another Python when the one asked for is missing: the check must not pass on it.
ran=$("$PY" -I -c 'import sys; print("%d.%d" % sys.version_info[:2])' | tr -d '\r')
[ "$ran" = "$PYTHON" ] || fail "the wheel was installed on Python $ran, not $PYTHON"
OWL="$UV_TOOL_BIN_DIR/owl"; [ -x "$OWL.exe" ] && OWL="$OWL.exe"
"$PY" -c "from importlib.metadata import version as v; print('resolved: typer', v('typer'), 'click', v('click'), 'probeowl', v('probeowl'))"

echo "== owl --version"
"$OWL" --version || fail "owl --version"

echo "== the demo's data, applications and fake APIs are in the wheel, and nothing else of dev/"
"$PY" -I - "$WHEEL" "$REPO/dev/demo/config" <<'CHECK' || fail "the demo's files in the wheel"
import pathlib, sys, zipfile
names = zipfile.ZipFile(sys.argv[1]).namelist()
demo = sorted(n for n in names if n.startswith("probeowl/demo/"))
config = pathlib.Path(sys.argv[2])
applications = [f"probeowl/demo/config/{p.relative_to(config).as_posix()}" for p in config.rglob("*.yaml")]
assert len(applications) == 11, applications
wanted = ["probeowl/demo/__init__.py", "probeowl/demo/data.py", "probeowl/demo/demo.db",
          "probeowl/demo/fakes/door_controller.py", "probeowl/demo/fakes/payments.py"]
assert demo == sorted(wanted + applications), demo
CHECK

echo "== nothing installed reaches a file keyring"
# The packaged code, as installed: no old CI switch, no keyrings.alt, no keyring default backend.
"$PY" -I "$REPO/dev/release/keyring_scan.py" "$TOOL" || fail "the installed package can reach a file or registry keyring"

for case in uat prod-uat; do
  echo "== owl init: $case"
  folder="$WORK/$case/probeowl"
  "$PY" -I "$REPO/dev/release/init_answers.py" "$case" "$folder" "sqlite:///$WORK/$case/store.db" >"$WORK/init-$case.log" 2>&1 \
    || { tail -40 "$WORK/init-$case.log"; fail "owl init ($case)"; }
  grep -q "owl serve --config" "$WORK/init-$case.log" || { tail -20 "$WORK/init-$case.log"; fail "owl init ($case) did not finish"; }
  echo "== owl check: $case"
  "$OWL" check "$folder" || fail "owl check ($case)"
done

echo "== a PostgreSQL store without its driver: one line naming the extra, no traceback (#209)"
# The wheel alone has no PostgreSQL driver. The address is never reached: the driver is missed first.
out=$(PROBEOWL_STORE_URL="postgresql+psycopg://probeowl@127.0.0.1:1/probeowl" "$OWL" store init 2>&1) && fail "owl store init passed without a PostgreSQL driver"
echo "$out" | grep -qF 'install it with: uv tool install "probeowl[postgresql]"' || { echo "$out"; fail "the missing driver's line"; }
echo "$out" | grep -q "Traceback" && { echo "$out"; fail "a traceback for a missing driver"; }

echo "== a store that is down: one line with a fixed reason, no traceback, never its URL (#226)"
out=$("$OWL" store init --url "mariadb+pymysql://probeowl@127.0.0.1:1/probeowl" 2>&1) && fail "owl store init passed on a closed port"
echo "$out" | grep -qF "error: the store could not be reached" || { echo "$out"; fail "the line for a store that is down"; }
echo "$out" | grep -q "Traceback\|127.0.0.1" && { echo "$out"; fail "a traceback or the store's address for a store that is down"; }

echo "== owl serve's first page"
"$OWL" serve --config "$WORK/prod-uat/probeowl" --port "$PORT" --url "sqlite:///$WORK/prod-uat/store.db" >"$WORK/serve.log" 2>&1 &
pids+=($!)
for _ in $(seq 60); do curl -sf -o /dev/null "http://127.0.0.1:$PORT/api/applications" && break; sleep 1; done
curl -sf "http://127.0.0.1:$PORT/" | grep -q "<title>ProbeOwl" || { tail -20 "$WORK/serve.log"; fail "the first page"; }
curl -sf "http://127.0.0.1:$PORT/api/applications" | grep -q '"wallet"' || fail "the applications API"
curl -sf -o /dev/null "http://127.0.0.1:$PORT/guide/" || fail "the guide"
echo "== owl demo, from the wheel alone, to its first result (#269)"
# A home of its own: owl demo keeps its folder and store under ~/.probeowl/demo. No config
# folder, store, keychain entry or database is given to it, and the two APIs it starts are its own.
DEMO_PORT=$((PORT + 1))
mkdir -p "$WORK/demo-home"
HOME="$WORK/demo-home" USERPROFILE="$WORK/demo-home" PROBEOWL_CONFIG="$WORK/none" PROBEOWL_STORE_URL="sqlite:///$WORK/not-the-demos.db" \
  "$OWL" demo --port "$DEMO_PORT" >"$WORK/demo.log" 2>&1 &
pids+=($!)
for _ in $(seq 60); do curl -sf -o /dev/null "http://127.0.0.1:$DEMO_PORT/api/setup" && break; sleep 1; done
head -1 "$WORK/demo.log" | grep -qxF "Demo: invented data bundled with ProbeOwl. Nothing here is your system." || { cat "$WORK/demo.log"; fail "owl demo's first line"; }
"$PY" -I "$REPO/backend/ci/demo_exit_check.py" "http://127.0.0.1:$DEMO_PORT" || { tail -30 "$WORK/demo.log"; fail "the demo's exit check"; }
[ -f "$WORK/demo-home/.probeowl/demo/store.db" ] || fail "the demo's own store"
[ ! -e "$WORK/not-the-demos.db" ] || fail "owl demo wrote to the store PROBEOWL_STORE_URL names"
echo "== passed: $(basename "$WHEEL")  sha256 $(sha256sum "$WHEEL" | cut -d' ' -f1)"
