# Cogdex Desktop (Tauri 2)

macOS shell around the Cogdex HTTP API. On launch it **attaches** to
`http://127.0.0.1:8742` if `/health` is up, otherwise it starts
`uv run cogdex serve` from the repo root with a generated bearer token.

## Prerequisites

- macOS with Xcode CLT
- [Rust](https://rustup.rs/) (`rustc`, `cargo`)
- Node 20+
- [uv](https://docs.astral.sh/uv/) + Ollama (same as the Python backend)
- Backend deps: from repo root, `uv sync`

## Develop

```bash
# terminal 1 (optional — app can start serve itself)
cd /path/to/cogdex
uv run cogdex serve

# terminal 2
cd desktop
npm install
npm run tauri:dev
```

UI design references live in `design/` (Stitch export). They are not bundled into the app.

## Build

```bash
cd desktop
npm run tauri:build
```

## Notes

- If you already started `cogdex serve` yourself, paste its token when prompted (or set `COGDEX_API_TOKEN` before launching the app).
- Closing the window kills a backend **started by the app**; it will not kill an attached external server.
