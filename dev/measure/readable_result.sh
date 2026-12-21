# Author: @SaadZarook
# Can a result be read alone (#218)? Serves the examples against the native test databases, runs
# each planted fault as a person would, and prints yes or no for every failed expectation: is it
# in words, and does it name the record's values. Read-only; nothing is written to a probed
# database, and its own store is a file deleted after.
#
#     bash dev/measure/readable_result.sh                         this checkout
#     bash dev/measure/readable_result.sh <owl> <examples> <version>   a release: its owl
#                                                                 program and its own examples
#
# Needs the native databases seeded (bash dev/native/verify.sh --exit seeds them), Oracle awake
# (bash dev/native/oracle_awake.sh in its own window; asleep, its runs end Not checked) and the fake
# APIs' ports 8081 and 8082 free. Spare port 7994 only. Passwords come from the native setup
# (dev/native/passwords.py) and are never printed.
set -u
REPO=$(cd "$(dirname "$0")/../.." && pwd)
PORT=7994
OWL=${1:-}
EXAMPLES=${2:-$REPO/examples}
VERSION=${3:-"$(cd "$REPO/backend" && uv version --short) (at $(git -C "$REPO" rev-parse --short HEAD))"}
for port in $PORT 8081 8082; do
  if netstat -an 2>/dev/null | grep -q "127.0.0.1:$port .*LISTEN"; then echo "port $port is busy" >&2; exit 1; fi
done

WORK=$(mktemp -d)
command -v cygpath >/dev/null && WORK=$(cygpath -m "$WORK")
stop() {
  # Only what this run started: whatever listens on its three ports.
  for port in $PORT 8081 8082; do
    powershell.exe -NoProfile -Command "Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id \$_.OwningProcess -Force }" >/dev/null 2>&1
  done
  rm -rf "$WORK"
}
trap stop EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
wait_for() {
  for _ in $(seq 120); do
    curl -s -o /dev/null "http://127.0.0.1:$1$2" && return 0
    sleep 0.5
  done
  return 1
}

exports="$(cd "$REPO/backend" && uv run --quiet python ../dev/native/passwords.py env)" || fail "the native passwords could not be read"
eval "$exports"
[ -n "${PROBEOWL_NATIVE_RO_PASSWORD:-}" ] || fail "no PROBEOWL_NATIVE_RO_PASSWORD: run dev/native/passwords.py init"

(cd "$REPO/backend" && uv run --quiet python ../dev/native/make_config.py "$EXAMPLES" "$WORK/config") || fail "the config could not be made"
export PROBEOWL_STORE_URL="sqlite:///$WORK/store.db"
owl() { if [ -n "$OWL" ]; then "$OWL" "$@"; else (cd "$REPO/backend" && uv run --quiet owl "$@"); fi; }
owl store init >"$WORK/store.log" 2>&1 || { cat "$WORK/store.log"; fail "owl store init"; }

(cd "$REPO" && uv run --quiet dev/fakes/payments.py >"$WORK/payments.log" 2>&1 &)
(cd "$REPO" && uv run --quiet dev/fakes/door_controller.py >"$WORK/door.log" 2>&1 &)
wait_for 8081 / && wait_for 8082 / || fail "the fake APIs did not start"
(owl serve --config "$WORK/config" --port "$PORT" >"$WORK/serve.log" 2>&1 &)
wait_for "$PORT" /api/applications || { tail -20 "$WORK/serve.log"; fail "owl serve did not answer"; }

(cd "$REPO/backend" && uv run --quiet python ../dev/measure/readable_result.py "http://127.0.0.1:$PORT" "$VERSION")
