# Technical Decisions

## Initial decisions

| Decision | Rationale |
|---|---|
| FastAPI with Pydantic settings | Typed HTTP boundary and server-side environment configuration. |
| React + TypeScript + Vite | Small, typed browser application with a fast local development loop. |
| Tailwind CSS plus a small brand stylesheet | Utility styling with shared brand tokens and responsive layout rules. |
| Public health endpoint contains no secret settings | Prevents operational endpoints from leaking credentials or implying provider authorization. |
| Provider-backed values are not mocked in application paths | Avoids falsely presenting demo data as measured analytics or successful publishing. |
| Start with a modular monolith | Keeps initial deployment and local operation simple while preserving service boundaries for future workers. |
| SQLAlchemy 2 models with Alembic migrations | Keeps SQLite development and PostgreSQL production schemas explicit and reviewable; app startup never mutates schema. |

## Revisit when

- A production deployment is selected: configure managed PostgreSQL, object storage, worker isolation, backups, and HTTPS.
- Social API access is granted: implement the official OAuth and publishing contracts against approved scopes and quotas.
- Workload measurements justify it: introduce Redis-backed workers rather than adding operational complexity prematurely.
