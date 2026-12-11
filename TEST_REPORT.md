# Test Report

## Latest verified milestone

- Backend: `.venv/bin/pytest` — **35 passed, 1 skipped** (the optional real-FFmpeg render test is skipped when FFmpeg/ffprobe are absent).
- Backend lint: `.venv/bin/ruff check backend` — **passed**.
- Frontend: `cd frontend && npm run build` — **passed** (TypeScript and Vite production build).
- Database: SQLite Alembic `upgrade head` through revision `0012_render_jobs` — **passed**.
- Schema parity: Alembic `check` against current SQLAlchemy metadata — **passed**.
- Rendering: command bounds, probe validation, rights gating, idempotency, owner scoping, success/failure lifecycle, and derived-asset persistence tested with a mocked renderer. Real FFmpeg end-to-end coverage exists but requires a host with FFmpeg installed.
- Compose: YAML parsed and service/shared media configuration assertions passed offline.
- YouTube publishing: resumable upload and publish lifecycle tested using mocked HTTP transport/provider function; **no live upload was made**.
- Media: MP4 top-level box validation, upload size/type handling, checksum deduplication, and rights-attestation flow tested.
- Docker Compose runtime: **not verified**; the Compose plugin/daemon is not available in the environment. YAML parsing is not a container test.
- External integrations: no real Google/Meta OAuth, YouTube API, Ollama model, or SMTP calls were made.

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
