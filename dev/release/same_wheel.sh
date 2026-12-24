# Author: @SaadZarook
# The release wheel is the same file whatever day it is built (#155): build it twice from this
# checkout, the second time with the clock moved some days ahead, and compare the two.
#
#     bash dev/release/same_wheel.sh [days]      days defaults to 3; needs faketime (Linux)
#
# MkDocs dated the guide's sitemap with the day it ran, so a wheel built the day after had another
# sha256. guide_build.py now pins that date. This fails if anything else in the build reads the
# clock, and names the files that differ.
set -u
REPO=$(cd "$(dirname "$0")/../.." && pwd)
DAYS=${1:-3}
command -v uv >/dev/null || { echo "uv is not on PATH" >&2; exit 1; }
command -v faketime >/dev/null || { echo "faketime is not on PATH: apt install faketime" >&2; exit 1; }
WORK=$(mktemp -d)
fail() { echo "FAIL: $*" >&2; exit 1; }

build() {  # build <name> [command that moves the clock]
  name=$1; shift
  (cd "$REPO/backend" && "$@" uv build --wheel -o "$WORK/$name" >"$WORK/$name.log" 2>&1) \
    || { tail -20 "$WORK/$name.log"; fail "the wheel did not build ($name)"; }
}

echo "== build today"
build today
echo "== build $DAYS days ahead"
# Only the calendar moves: Node.js waits on the monotonic clock, and hangs if that one jumps.
build ahead faketime --exclude-monotonic -f "+${DAYS}d"
faketime --exclude-monotonic -f "+${DAYS}d" date -u +"   its clock said %Y-%m-%d"

echo "== compare"
uv run --no-project python -I "$REPO/dev/release/same_wheel.py" "$WORK"/today/*.whl "$WORK"/ahead/*.whl \
  || fail "the two builds are not the same file"
