# Releasing the Mac app

For maintainers. Shipping an update needs the private updater key and access to the
downloads and website repositories.

## Package a Mac build

Apple silicon only. The result is an ad-hoc signed `.dmg`, not notarized (testers use System
Settings → Privacy & Security → Open Anyway).

```bash
cd desktop
npm run build:mac
```

That script:

1. Copies a standalone CPython 3.12 into `desktop/src-tauri/resources/python/`
   and installs the locked dependencies plus the `cogdex` wheel.
2. Ad-hoc signs every Mach-O file (Apple silicon refuses unsigned native code).
3. Smoke-tests `import cogdex` and `GET /health`.
4. Runs `tauri build --target aarch64-apple-darwin`.

Output:

- `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Cogdex_<version>_aarch64.dmg`
- `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/macos/Cogdex.app`

`desktop/src-tauri/resources/` is gitignored; rebuild it on each machine.

Publish the `.dmg` on a public GitHub Release of
[cogdex-ai/cogdex-ai.github.io](https://github.com/cogdex-ai/cogdex-ai.github.io).
Install instructions live at [cogdex.app/install.html](https://cogdex.app/install.html).

## Ship an update

Installed copies do **not** check for updates on their own. In **Settings → Check
for updates**, the app reads `https://cogdex.app/latest.json`. If a newer build
exists, a card shows the version and what changed (the note you pass to the
release script). Nothing downloads until the user clicks **Update**. Updates
must be signed with the updater key, which is separate from Apple signing:

- Private key: `~/.tauri/cogdex-updater.key`
- Its password: Keychain item `cogdex-updater-key`
  (`security find-generic-password -s cogdex-updater-key -w`)
- Public key: `plugins.updater.pubkey` in `desktop/src-tauri/tauri.conf.json`

Back up the key file and password together (a password manager is fine). If
they are lost, existing installs can never be updated again and testers must
reinstall by hand.

```bash
scripts/release_mac.sh 0.2.0 "Fixes reading HEIC photos"   # bump, build, sign, stage, upload
scripts/release_mac.sh --publish 0.2.0                     # after the release files download
```

The first command commits the version bump, tags it, builds into
`dist/release/v0.2.0/`, and uploads the DMG and `.app.tar.gz` with the `gh` CLI
if it is installed and signed in (otherwise it prints what to upload). The second
refuses to run until both files download from GitHub, then pushes `latest.json`
and the new install link to the site checkout (`~/PycharmProjects/cogdex-site`,
or `COGDEX_SITE_DIR`).
