#!/usr/bin/env bash
# Production Apple-silicon build: bundled Python + Cogdex.app + .dmg
#
# Usage: scripts/build_mac.sh    or    cd desktop && npm run build:mac

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# rustup installs cargo here. Terminal.app often does not load ~/.zshrc,
# so `npm run build:mac` would fail with "cargo: No such file or directory".
if [ -f "$HOME/.cargo/env" ]; then
  # shellcheck disable=SC1091
  . "$HOME/.cargo/env"
fi
export PATH="$HOME/.cargo/bin:$PATH"

command -v cargo >/dev/null || {
  echo "Rust is not installed. Run the command at https://rustup.rs then try again." >&2
  exit 1
}

# Updates are signed with this key; the app only installs updates that verify
# against the public key in tauri.conf.json. Losing it means existing installs
# can no longer be updated, so keep a backup of the file and its password.
KEY_FILE="${COGDEX_UPDATER_KEY:-$HOME/.tauri/cogdex-updater.key}"
if [ -z "${TAURI_SIGNING_PRIVATE_KEY:-}" ]; then
  [ -f "$KEY_FILE" ] || {
    echo "Updater signing key not found at $KEY_FILE." >&2
    exit 1
  }
  TAURI_SIGNING_PRIVATE_KEY="$(cat "$KEY_FILE")"
  export TAURI_SIGNING_PRIVATE_KEY
fi
if [ -z "${TAURI_SIGNING_PRIVATE_KEY_PASSWORD:-}" ]; then
  TAURI_SIGNING_PRIVATE_KEY_PASSWORD="$(security find-generic-password -s cogdex-updater-key -w)" || {
    echo "Password for the updater key is not in the Keychain (item cogdex-updater-key)." >&2
    exit 1
  }
  export TAURI_SIGNING_PRIVATE_KEY_PASSWORD
fi

"$ROOT/scripts/build_backend.sh"
cd "$ROOT/desktop"
npx tauri build --target aarch64-apple-darwin --config src-tauri/tauri.bundle.conf.json
