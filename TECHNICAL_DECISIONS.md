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
| Keep Google/Meta OAuth tokens encrypted with Fernet | OAuth credentials are never returned to the frontend; production startup requires a valid server-only encryption key. |
| Require an explicit media-rights attestation before publishing | Uploading a file does not establish a license; the UI and API preserve this limitation instead of claiming verification. |
| Use Google’s resumable YouTube upload API and stream files | Avoids loading a whole upload into process memory and uses the official provider API. |
| Do not automatically retry uncertain provider uploads | A timeout may happen after a provider accepted the video; ambiguous delivery is surfaced for manual review to avoid duplicate posts. |
| Keep publishing execution explicit until durable worker recovery exists | APScheduler currently refreshes trends; it does not claim to execute scheduled publishing jobs. |
| Store local media on the configured persistent volume | Simple for local development and Compose; production object storage is a required future service. |
| Render with a fixed FFmpeg argv and no shell | User-controlled text never becomes a command line; the profile, codecs, filter graph, and muxer flags are server constants. |
| Snapshot render limits on each job | A configuration change cannot widen an already-created job; duration, byte, thread, and timeout limits are auditable. |
| Require a probe-validated output before publishing it | Codec, resolution, frame rate, and duration drift are rejected instead of trusting FFmpeg’s exit code alone. |
| Create rendered output as a new derived `MediaAsset` | Preserves provenance (`rendered`), reuses the same checksum deduplication and publishing gates, and never overwrites the source. |

## Revisit when

- A production deployment is selected: configure managed PostgreSQL, object storage, worker isolation, backups, and HTTPS.
- Social API access is granted: implement the official OAuth and publishing contracts against approved scopes and quotas.
- A production deployment is selected: review migration history against existing deployment data and provision object storage/backup infrastructure.
- Workload measurements justify it: introduce Redis-backed workers rather than adding operational complexity prematurely.
