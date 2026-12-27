#!/usr/bin/env bash
# Build the self-contained Python backend that ships inside Cogdex.app.
#
# Output: desktop/src-tauri/resources/python/ — a relocatable standalone CPython
# (Apple silicon) with cogdex and its locked dependencies installed. The Tauri
# bundle copies it to Cogdex.app/Contents/Resources/python/.
#
# Usage: scripts/build_backend.sh        (from anywhere; safe to re-run)

set -euo pipefail

PY_VERSION="3.12"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/desktop/src-tauri/resources/python"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

step() { printf '\n==> %s\n' "$*"; }

[ "$(uname -m)" = "arm64" ] || { echo "Build on an Apple silicon Mac." >&2; exit 1; }
command -v uv >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/" >&2; exit 1; }

step "Standalone Python $PY_VERSION"
uv python install "$PY_VERSION" >/dev/null
# --system: otherwise an activated .venv is returned, and a venv is not relocatable.
BASE_PY="$(cd "$WORK" && uv python find --managed-python --system --no-project "$PY_VERSION")"
BASE_ROOT="$(cd "$(dirname "$BASE_PY")/.." && pwd -P)"
[ ! -e "$BASE_ROOT/pyvenv.cfg" ] || { echo "$BASE_ROOT is a virtual environment, not a standalone Python." >&2; exit 1; }
echo "$BASE_ROOT"

rm -rf "$OUT"
mkdir -p "$(dirname "$OUT")"
ditto "$BASE_ROOT" "$OUT"
PY="$OUT/bin/python3"
STDLIB="$OUT/lib/python$PY_VERSION"

# This copy is private to the app, so installing packages into it is intended.
rm -f "$STDLIB/EXTERNALLY-MANAGED"

step "Removing parts the backend never uses (Tk, IDLE, pip, headers)"
rm -rf "$OUT/include" "$OUT/share" \
  "$OUT"/lib/libtcl* "$OUT"/lib/libtk* "$OUT"/lib/tcl* "$OUT"/lib/tk* \
  "$OUT"/lib/itcl* "$OUT"/lib/thread* "$OUT/lib/pkgconfig" \
  "$STDLIB"/{idlelib,tkinter,turtledemo,ensurepip,lib2to3,test} \
  "$STDLIB"/lib-dynload/_tkinter*.so \
  "$STDLIB"/site-packages/pip*
find "$OUT/bin" -mindepth 1 ! -name python3 ! -name "python$PY_VERSION" -delete

step "Installing cogdex and its locked dependencies"
cd "$ROOT"
uv build --wheel --out-dir "$WORK/dist" >/dev/null
uv export --frozen --no-dev --no-emit-project --no-hashes --format requirements-txt \
  -o "$WORK/requirements.txt" >/dev/null
uv pip install --quiet --python "$PY" -r "$WORK/requirements.txt"
uv pip install --quiet --python "$PY" --no-deps "$WORK"/dist/cogdex-*.whl
# Test suites and C headers shipped inside wheels.
rm -rf "$STDLIB/site-packages/PyObjCTest"

step "Precompiling bytecode (the app bundle is read-only at runtime)"
find "$OUT" -name __pycache__ -type d -prune -exec rm -rf {} +
# unchecked-hash: the .pyc stays valid even when bundling changes file times.
"$PY" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$STDLIB" >/dev/null

step "Ad-hoc signing native code (Apple silicon refuses unsigned code)"
signed=0
while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q 'Mach-O'; then
    codesign --force --sign - --timestamp=none "$f" 2>/dev/null
    signed=$((signed + 1))
  fi
done < <(find "$OUT" -type f \( -name '*.so' -o -name '*.dylib' -o -perm -u+x \) -print0)
echo "$signed files signed"

step "Smoke test"
env -i HOME="$HOME" PATH=/usr/bin:/bin PYTHONNOUSERSITE=1 "$PY" -c \
  "import cogdex.api, sqlite_vec, pypdfium2, ocrmac, sqlite3; \
   c = sqlite3.connect(':memory:'); c.enable_load_extension(True); sqlite_vec.load(c); \
   print('imports ok, sqlite-vec', c.execute('select vec_version()').fetchone()[0])"

SMOKE="$WORK/smoke"
mkdir -p "$SMOKE/data" "$SMOKE/sync"
PORT=8799
env -i HOME="$HOME" PATH=/usr/bin:/bin PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 \
  COGDEX_DATA_DIR="$SMOKE/data" COGDEX_SYNC_DIR="$SMOKE/sync" \
  COGDEX_API_TOKEN=smoke COGDEX_EXPIRY_NOTIFICATIONS=false \
  "$PY" -m cogdex.cli serve --port "$PORT" >"$SMOKE/serve.log" 2>&1 &
SERVE_PID=$!
ok=""
for _ in $(seq 1 40); do
  if curl -fs "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then ok=1; break; fi
  sleep 0.5
done
kill "$SERVE_PID" 2>/dev/null || true
wait "$SERVE_PID" 2>/dev/null || true
if [ -z "$ok" ]; then
  echo "Backend did not become healthy. Log:" >&2
  cat "$SMOKE/serve.log" >&2
  exit 1
fi
echo "serve answered /health"

step "Done: $(du -sh "$OUT" | cut -f1) at ${OUT#"$ROOT"/}"
