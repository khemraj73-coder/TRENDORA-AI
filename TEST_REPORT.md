# Test Report

## Latest verified milestone

- Backend: `.venv/bin/pytest` — **85 passed** (real FFmpeg render/thumbnail/voiceover-mix tests included and passing on this host with FFmpeg 9.1 installed; they skip when FFmpeg is absent). A live Piper Nepali synthesis (ne_NP-google-medium via piper-tts) was also verified manually on this host (5.2s WAV), including fixing UTF-8 stdin encoding for Devanagari text.
- Backend lint: `.venv/bin/ruff check backend` — **passed**.
- Frontend: `cd frontend && npm run build` — **passed** (TypeScript and Vite production build).
- Database: SQLite Alembic `upgrade head` through revision `0016_token_version_rate_limit` — **passed**; downgrade/upgrade of `0012` verified reversible.
- Schema parity: Alembic `check` against current SQLAlchemy metadata — **passed**.
- Rendering: command bounds, probe validation, rights gating, idempotency, owner scoping, success/failure lifecycle, storyboard ASS subtitles, and derived-asset persistence tested with a mocked renderer plus a real FFmpeg end-to-end render.
- Publishing/autonomy: shared executor lifecycle for YouTube and Facebook (mocked transports), scheduled-worker due/future/emergency-stop behavior, trend-research task execution, analytics sync, memory CRUD/export, email-not-configured honesty, Piper voiceover (mocked binary), Command Center plan validation, and auth rate-limit code paths are covered. No live provider call has been made.
- Compose: YAML parsed and service/shared media configuration assertions passed offline.
- YouTube publishing: resumable upload and publish lifecycle tested using mocked HTTP transport/provider function; **no live upload was made**.
- Media: MP4 top-level box validation, upload size/type handling, checksum deduplication, and rights-attestation flow tested.
- Docker Compose runtime: **not verified**; the Compose plugin/daemon is not available in the environment. YAML parsing is not a container test.
- External integrations: no real Google/Meta OAuth, YouTube API, Ollama model, or SMTP calls were made.

## Local setup verification (2026-12-12, this Windows host)

- Piper Nepali TTS: live synthesis verified (`ne_NP-google-medium` via `piper-tts`, 5.2s WAV). Fixed UTF-8 stdin/stdout handling for Devanagari text in all subprocess adapters (Piper stdin, Whisper/FFmpeg output capture) and SRT filename handling in transcription.
- Whisper: whisper.cpp v1.9.2 (`whisper-cli.exe`) + `ggml-base.bin` transcribed the Piper Nepali WAV (cues/timing correct; base model mis-recognizes Nepali script as Arabic — a larger model is needed for accurate Nepali transcripts).
- PostgreSQL: portable PostgreSQL 19 binaries — Alembic `upgrade head` through `0016` and `check` (metadata parity) pass against a live local server. Docker runtime remains unverified (Docker not installed on this host).
- Windows app: PyInstaller backend + **Electron native-window shell** with NSIS installer compile succeed (`TRENDORA-AI-Setup.exe`, ~116MB with bundled backend). The unpacked Electron app was smoke-tested live (it spawns the bundled backend, health + homepage 200, auto-migrations on first run); a windowed-stdio crash was found and fixed (devnull std streams + crash log). electron-builder must run from a path without spaces on this host.
- Android app: Capacitor debug APK builds successfully with JDK 21 + Android SDK 34/37 (`TRENDORA-AI.apk`, ~4.6MB, debug-signed). iOS requires macOS/Xcode and is documented in PACKAGING.md.
- UI: simplified to an OpenCode-style layout — Home landing with a large command box and quick actions, short sidebar labels, flat panels, light/dark themes.

## Warning

Pytest reports one upstream `StarletteDeprecationWarning` because the current TestClient integration uses `httpx`. It does not fail the suite; revisit when compatible replacement dependencies are available.

## Repeatable commands

```sh
.venv/bin/ruff check backend
.venv/bin/pytest
cd frontend && npm run build
DATABASE_URL=sqlite:////tmp/trendora-check.sqlite3 .venv/bin/alembic -c backend/alembic.ini upgrade head
DATABASE_URL=sqlite:////tmp/trendora-check.sqlite3 .venv/bin/alembic -c backend/alembic.ini check
```
