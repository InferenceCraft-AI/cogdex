#!/usr/bin/env bash
# Ship a new Cogdex version to testers.
#
#   scripts/release_mac.sh 0.1.1 "What changed, in one line"   build, sign, stage, upload
#   scripts/release_mac.sh --publish 0.1.1                     announce it to installed apps
#
# The first step bumps the version, builds the DMG and the signed update archive,
# and uploads both to a GitHub release (with the gh CLI, or tells you what to
# upload by hand). The second step checks the uploaded files download, then
# pushes latest.json and the new install link to cogdex.app. Installed copies
# see it the next time they tap Check for updates in Setup.

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SITE="${COGDEX_SITE_DIR:-$HOME/PycharmProjects/cogdex-site}"
REPO="cogdex-ai/cogdex-ai.github.io"
STAGE="$ROOT/dist/release"

die() { echo "$*" >&2; exit 1; }

current_version() {
  node -p "require('$ROOT/desktop/src-tauri/tauri.conf.json').version"
}

assets_for() {
  local v="$1"
  echo "Cogdex_${v}_aarch64.dmg Cogdex_${v}_aarch64.app.tar.gz"
}

url_for() {
  echo "https://github.com/$REPO/releases/download/v$1/$2"
}

publish() {
  local v="$1"
  [ -f "$STAGE/v$v/latest.json" ] || die "Nothing staged for $v. Run: scripts/release_mac.sh $v \"notes\""
  [ -d "$SITE/.git" ] || die "Site checkout not found at $SITE (set COGDEX_SITE_DIR)."

  for asset in $(assets_for "$v"); do
    code=$(curl -s -o /dev/null -w "%{http_code}" -L -I "$(url_for "$v" "$asset")")
    [ "$code" = "200" ] || die "$asset is not downloadable yet (HTTP $code). Upload it to the v$v release first."
  done

  git -C "$SITE" pull -q --ff-only
  cp "$STAGE/v$v/latest.json" "$SITE/latest.json"
  sed -i '' -E "s#releases/download/v[0-9.]+/Cogdex_[0-9.]+_aarch64\.dmg#releases/download/v$v/Cogdex_${v}_aarch64.dmg#" "$SITE/install.html"
  git -C "$SITE" add latest.json install.html
  git -C "$SITE" commit -qm "Release Cogdex $v"
  git -C "$SITE" push -q
  echo "Published $v. Installed copies see it when they tap Check for updates in Setup."
}

if [ "${1:-}" = "--publish" ]; then
  [ -n "${2:-}" ] || die "Usage: scripts/release_mac.sh --publish VERSION"
  publish "$2"
  exit 0
fi

VERSION="${1:-}"
NOTES="${2:-}"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "Usage: scripts/release_mac.sh VERSION \"notes\"  (for example 0.1.1)"
[ -n "$NOTES" ] || die "Add a one-line note about what changed; testers see it."
[ -z "$(git -C "$ROOT" status --porcelain)" ] || die "Commit or stash your changes first, so the release matches the code."

OLD="$(current_version)"
if [ "$OLD" != "$VERSION" ]; then
  node -e "
    const [a, b] = ['$OLD', '$VERSION'].map(v => v.split('.').map(Number));
    const newer = b[0] - a[0] || b[1] - a[1] || b[2] - a[2];
    if (newer <= 0) { console.error('$VERSION is not newer than $OLD'); process.exit(1); }
  "
  node -e "
    const fs = require('fs');
    for (const f of ['desktop/src-tauri/tauri.conf.json', 'desktop/package.json']) {
      const p = '$ROOT/' + f, j = JSON.parse(fs.readFileSync(p, 'utf8'));
      j.version = '$VERSION';
      fs.writeFileSync(p, JSON.stringify(j, null, 2) + '\n');
    }
    const cargo = '$ROOT/desktop/src-tauri/Cargo.toml';
    fs.writeFileSync(cargo, fs.readFileSync(cargo, 'utf8').replace(/^version = \".*\"$/m, 'version = \"$VERSION\"'));
  "
fi

"$ROOT/scripts/build_mac.sh"
git -C "$ROOT" add desktop/src-tauri/tauri.conf.json desktop/package.json desktop/src-tauri/Cargo.toml desktop/src-tauri/Cargo.lock
git -C "$ROOT" diff --cached --quiet || git -C "$ROOT" commit -qm "Release $VERSION"
git -C "$ROOT" tag -f "v$VERSION" >/dev/null

TARGET="$(cd "$ROOT/desktop/src-tauri" && cargo metadata --format-version 1 --no-deps | node -p "JSON.parse(require('fs').readFileSync(0)).target_directory")"
BUNDLE="$TARGET/aarch64-apple-darwin/release/bundle"
OUT="$STAGE/v$VERSION"
rm -rf "$OUT" && mkdir -p "$OUT"
cp "$BUNDLE/dmg/Cogdex_${VERSION}_aarch64.dmg" "$OUT/"
cp "$BUNDLE/macos/Cogdex.app.tar.gz" "$OUT/Cogdex_${VERSION}_aarch64.app.tar.gz"
SIGNATURE="$(cat "$BUNDLE/macos/Cogdex.app.tar.gz.sig")"

VERSION="$VERSION" NOTES="$NOTES" SIGNATURE="$SIGNATURE" \
URL="$(url_for "$VERSION" "Cogdex_${VERSION}_aarch64.app.tar.gz")" node -e "
  const e = process.env;
  const manifest = {
    version: e.VERSION,
    notes: e.NOTES,
    pub_date: new Date().toISOString().replace(/\.\d+Z$/, 'Z'),
    platforms: { 'darwin-aarch64': { signature: e.SIGNATURE, url: e.URL } },
  };
  require('fs').writeFileSync('$OUT/latest.json', JSON.stringify(manifest, null, 2) + '\n');
"

echo
echo "Built Cogdex $VERSION in $OUT"
if command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then
  gh release create "v$VERSION" --repo "$REPO" --title "Cogdex $VERSION" --notes "$NOTES" \
    "$OUT/Cogdex_${VERSION}_aarch64.dmg" "$OUT/Cogdex_${VERSION}_aarch64.app.tar.gz"
  echo "Uploaded. When you're ready: scripts/release_mac.sh --publish $VERSION"
else
  cat <<EOF

Upload these two files to a new release:
  1. Open https://github.com/$REPO/releases/new
  2. Tag: v$VERSION   Title: Cogdex $VERSION   Notes: $NOTES
  3. Drag in:
       $OUT/Cogdex_${VERSION}_aarch64.dmg
       $OUT/Cogdex_${VERSION}_aarch64.app.tar.gz
  4. Publish the release (not as a draft).

Then run: scripts/release_mac.sh --publish $VERSION
EOF
fi
