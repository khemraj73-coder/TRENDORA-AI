# Test Report

## Latest run

Foundation and persistence schema, 2026-12-11:

- Backend: `pytest` — **5 passed**.
- Backend lint: `ruff check backend` — **passed**.
- Frontend: `cd frontend && npm run build` — **passed** (TypeScript and Vite production build).
- Live API: started Uvicorn and requested `/api/v1/health` and `/api/v1/ready` — **passed**.
- SQLite migration: upgrade, Alembic model parity check, downgrade, and re-upgrade — **passed**.
- Pytest emitted a Starlette deprecation warning about the current `httpx` test client integration; tests pass. Revisit when updating the test-client dependency.

## Required checks for Phase 1

- Backend: health response shape, public settings only, comma-separated CORS configuration, DB readiness, and data persistence.
- Frontend: production TypeScript/Vite build.
- Runtime: API startup and health response.
- Database: migration parity and reversible SQLite migration.
