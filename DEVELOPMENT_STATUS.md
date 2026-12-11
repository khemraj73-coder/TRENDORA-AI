# Development Status

## Current milestone

**State:** Foundation, authenticated API with RBAC/audit/password-reset, content/task domains, YouTube + Google Trends discovery, Google/Meta OAuth, user-controlled automation policy, private media library with licensed Pexels stock sourcing, bounded FFmpeg rendering with subtitle burn-in and thumbnails, multi-engine TTS (Kokoro/Chatterbox/Piper) with narration mixing, a shared publishing executor for YouTube and Facebook Reels, scheduled publishing, a six-type agent-task executor with an autonomous trend→script→quality-gate→voice chain and daily planner, measured analytics auto-sync with insights/audience aggregates, memory controls, email notifications including weekly reports, a Command Center planner, and auth rate limiting are implemented. Remaining gaps are external: live provider credentials/app approvals, premium TTS/Whisper installs, and production deployment verification.

## Verified implementation

- Branded responsive React/TypeScript application with registration/login, account connections, automation policy, trends, content strategy/script generation, publishing jobs, and video library.
- FastAPI and SQLAlchemy with SQLite/PostgreSQL configuration and Alembic migrations through `0016_token_version_rate_limit`.
- PBKDF2 password hashing, signed bearer tokens, authenticated user ownership checks, encrypted OAuth tokens, single-use/expiring OAuth state, and production secret validation.
- Google and Meta official OAuth initiation/callback flows. YouTube account selection, authorized scopes, and credential persistence are implemented; live OAuth requires configured provider credentials.
- YouTube Data API chart discovery persists measured snapshots and separates heuristic estimates from observed values.
- Ollama structured script/storyboard generation uses schema validation and configured-topic restrictions.
- Publishing permissions include manual/assisted/autonomous modes, platform/topic restrictions, daily caps, resource setting, and emergency stop. Account credentials cannot be exposed via the API.
- MP4 uploads are size-capped, isolated by user, checksummed/deduplicated, container-box checked, and require a user rights attestation before publishing.
- Official YouTube resumable-upload adapter and explicit publish endpoint use encrypted/refreshable OAuth tokens, private-by-default settings, one media asset per channel, and no automatic retry after uncertain provider delivery.
- Bounded FFmpeg render jobs (migration `0012`) convert a user-owned, rights-confirmed MP4 into a verified 1080×1920 H.264/AAC 30 FPS vertical MP4 with duration/size/thread/concurrency/timeout limits snapshotted per job and ffprobe validation before storage. Storyboard ASS burn-in, branded thumbnails, optional voiceover mixing, and Pexels stock downloads (license-recorded provenance) are implemented.
- Dockerfiles, Compose services, persistent SQLite/media volume, environment template, Nginx response headers, and a separate worker (trend refresh + scheduled publishing + agent-task execution) are present.
- Facebook Reels publishing uses the official resumable Graph API flow behind the same policy-checked executor as YouTube; the worker executes due queued jobs, defers on emergency stop/daily cap, and never auto-retries uncertain deliveries.
- Storyboard-linked renders burn ASS subtitles generated from scene on-screen text; branded thumbnails are generated from a video frame with Pillow; script voiceovers are synthesized with a configured local Piper binary/model.
- Analytics sync stores only provider-returned metrics; the worker auto-syncs on a schedule and insights/audience endpoints aggregate measured data deterministically. Memory CRUD/export, SMTP notifications (publish results, weekly reports, owner test send), password reset (generic response, hashed single-use tokens), owner-role RBAC for sensitive actions, and audit logging are implemented; auth endpoints are rate-limited per client per minute.
- Current offline checks: backend tests (85 passed, including real FFmpeg tests and a live Piper Nepali synthesis on this host), Ruff, frontend production build, and Alembic migration/parity checks through `0016`.

## Feature completion matrix

| Area | State | Notes |
|---|---|---|
| Brand and authenticated dashboard | Partially implemented | Working API-backed screens exist; full navigation, accessibility and light theme remain |
| Authentication and tenant boundaries | Implemented foundation | PBKDF2/JWT with token-version revocation (password change/reset signs out other sessions), ownership checks, DB-backed per-IP auth rate limiting, owner-role RBAC, password reset, and audit logs |
| Database and migrations | Implemented foundation | SQLite migration/parity verified through `0011`; PostgreSQL runtime not exercised |
| Agent tasks and orchestration | Partially implemented | Command Center turns natural-language goals into validated tasks; the worker executor runs `trend_research`, `script_writing`, `fact_check`, `copyright_check`, `voice_generation`, and `video_render` tasks end-to-end (with `TaskExecution` history) through shared services also used by the API. A guarded daily planner creates one trend-research task per autonomous user per day (skips emergency-stopped/inactive users). Remaining types still progress through explicit transitions |
| Trend intelligence | Partially implemented | YouTube chart API, Google Trends interest measurement (unofficial pytrends, clearly labelled, optional extra), and connected-Facebook-Page post engagement signals with persisted history; opportunity-score validation remains |
| Strategy/script/storyboard | Partially implemented | Ollama-powered structured generation shared by API and worker; model-assisted fact check and deterministic duplicate/copyright checks set script statuses, and the publishing executor blocks `flagged` scripts |
| Video assets and provenance | Partially implemented | Private MP4 upload, checksum, user attestation, and derived render assets; no independent license verification or object storage |
| Video production | Partially implemented | Bounded FFmpeg vertical transcode with probe-based QC, storyboard-linked ASS subtitle burn-in, branded thumbnails, multi-engine narration (Kokoro/Chatterbox/Piper — Piper Nepali live-verified on the dev host) mixed into renders via an optional voiceover asset, Whisper transcription to ASS (when whisper.cpp + model configured), Pexels licensed stock search/download, and Pollinations AI scene-image generation with recorded provenance |
| YouTube OAuth and upload | Implemented, externally gated | Real official adapter is covered with mocked transport; production OAuth/API quota/account not verified |
| Facebook OAuth and publishing | Implemented, externally gated | Resumable `video_reels` adapter (initialize → chunked transfer → finish) behind the shared policy-checked executor; mocked-transport tests pass; live publishing requires an approved Meta app and authorized Page |
| Scheduling/autonomy | Partially implemented | Worker polls due queued jobs (`PUBLISHING_POLL_SECONDS`), re-checks policy/account/rights, defers on emergency stop/daily cap, and marks definite failures failed; uncertain deliveries require manual review. Executor success chains trend→script→quality checks→voice for autonomous users; the daily planner seeds trend research and dedupes per day/script |
| Analytics and learning | Partially implemented | Manual + scheduled auto-sync of measured YouTube/Facebook metrics (migration `0013`), channel watch-time totals when the Analytics scope is granted, deterministic insights/audience aggregates, and a learning cycle that stores measured observations as unverified agent memory; automated strategy adjustment from observations remains manual/planner-mediated |
| Email and notifications | Partially implemented | Configurable SMTP with branded templates, publish-result notifications, weekly performance reports, password-reset mail, and owner test-send; delivery only claimed after SMTP acceptance |
| Memory controls | Implemented | Owner-scoped list/create/update/delete/export API and AI Memory dashboard page |
| Deployment/backup | Foundation only | Compose configuration exists; PostgreSQL 19 migration/parity runtime-verified locally with portable binaries; Docker daemon/cloud/HTTPS/backup runtime not verified (no Docker on dev host) |

## External blockers and limitations

- No Google/Meta app credentials, authorized production accounts, or provider quotas were available, so no live OAuth, trend API, or publishing request has been verified.
- A user must explicitly confirm media rights; TRENDORA AI does not independently validate a license.
- Docker Compose CLI/runtime was unavailable; only YAML parsing was used.
- Premium TTS extras (Kokoro/Chatterbox torch stacks) and Whisper are not installed in the default environment; engines report `<engine>_not_configured` until installed. FFmpeg 9.1 is available on the development host and covered by real render tests.
- Provider failures after an upload starts may be ambiguous. Such jobs are not automatically retried; verify the destination channel before taking another action.

## Next exact development task

External-gate verification and production hardening: configure Google/Meta app credentials and verify one live OAuth + publish + analytics cycle per platform; install the premium TTS extras (`pip install -e "backend[kokoro]"` plus espeak-ng, or `[chatterbox]` with a GPU recommended) and a Piper Nepali voice for Nepali narration; then exercise Docker Compose runtime, PostgreSQL migration, backups, and HTTPS termination in the target environment.

## Completion policy

A feature is complete only after implementation, integration, and tests are verified. See `API_INTEGRATION_STATUS.md` for provider gates and `TEST_REPORT.md` for checks actually run.
