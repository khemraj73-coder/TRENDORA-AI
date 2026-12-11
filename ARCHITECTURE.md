# Architecture

## Current system

```text
Browser (React + TypeScript + Vite)
          │ JSON / multipart; bearer token
          ▼
FastAPI API ───── SQLAlchemy + Alembic ───── SQLite / PostgreSQL
    ├── authentication, ownership and permission policies
    ├── Google/Meta OAuth state and encrypted credential storage
    ├── YouTube trends, Ollama content generation, publishing API
    ├── bounded FFmpeg render jobs (probe-verified 9:16 MP4)
    └── private media uploads ───── persistent local media volume

APScheduler worker ───── trend refresh · scheduled publishing · agent tasks
Nginx ───── frontend static hosting and API proxy
```

Publishing execution lives in one shared service (`publishing_service.run_publishing_job`) used by both the HTTP endpoint and the scheduled worker. It re-checks account scope, user policy, daily cap, topic restrictions, media rights, and script quality flags for every run, atomically claims the job (`queued → publishing`), and marks uncertain provider deliveries failed for manual review instead of retrying them. The worker executor runs trend research, script writing, fact/copyright checks, voice generation, and video render tasks through the same services as the API, chains autonomous steps (trend→script→quality→voice) with per-day/script dedupe, auto-syncs analytics, and seeds daily trend tasks for eligible autonomous users; other task types remain queued for explicit transitions.

The browser is untrusted. Provider credentials and OAuth tokens remain server-side. Authenticated API routes derive user scope from a bearer token. Content trends preserve measured inputs separately from heuristics. The media library isolates files by database owner and stores generated storage keys, not client paths.

## Provider and publishing boundaries

- Google/Meta OAuth uses expiring, single-use state; token ciphertext is protected by `TOKEN_ENCRYPTION_KEY`.
- YouTube uploads use the official resumable upload endpoint. The adapter streams the uploaded file and validates Google’s returned upload host.
- Publishing requires an authorized account, a user-configured policy, emergency stop disabled, a user-owned media asset, and a user rights attestation.
- A database uniqueness constraint prevents the same media asset from being submitted to one account twice. Ambiguous upload failures are marked and not automatically retried.
- Rendering is a local subprocess boundary: fixed FFmpeg argv (never a shell), rights-confirmed owner-only source, duration/size/thread/concurrency/timeout limits captured on the job, and an ffprobe gate before the output is stored as a derived asset. Storyboard-linked jobs burn ASS subtitles generated from scene on-screen text; thumbnails and Piper narration are separate derived assets.
- The scheduled worker refreshes YouTube trends, executes due publishing jobs, and runs queued `trend_research` agent tasks. Render jobs still execute synchronously through their endpoint with a per-process concurrency slot.

## Persistence

SQLAlchemy models and migrations currently cover users/profiles, content strategies/scripts/storyboards, tasks/executions, trends/snapshots, memory rows, platform accounts, OAuth states/credentials, automation policies, media assets, and publishing jobs. SQLite is the local default; PostgreSQL is supported by configuration but not runtime-validated here. Apply migrations explicitly; application startup does not mutate schema.

## Remaining architecture work

Add a durable worker queue and publish execution lifecycle, TTS/subtitle workers (the FFmpeg transcode path exists), object-storage abstraction, audit logs, provider analytics, notifications, and operational observability. The current media path is a local persistent volume, not cloud object storage. See `DEVELOPMENT_STATUS.md` for the verified completion matrix.

## Trust and safety boundaries

AI-generated assumptions are not user preferences or verified facts. No agent can execute unrestricted system commands. User policy cannot be changed by an AI agent. User attestation is not a substitute for an independent rights/licensing service. Platform API capabilities and quotas remain governed by their official terms and actual granted scopes.
