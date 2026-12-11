# Changelog

## Unreleased

- Add responsive TRENDORA AI branding, authenticated dashboard flows, and application health/readiness endpoints.
- Add SQLAlchemy persistence and Alembic migrations for authentication, tasks/executions, content strategies/scripts/storyboards, trends/snapshots, OAuth credentials, automation policy, uploaded media, and publishing jobs.
- Add PBKDF2 password hashing, bearer-token authentication, user-scoped API access, production secret validation, OAuth state expiry/single-use validation, and encrypted provider token storage.
- Add YouTube Data API trend discovery, durable observation snapshots, Ollama structured script/storyboard generation, and a separate trend-refresh worker.
- Add user-controlled manual/assisted/autonomous modes, publishing platform/topic policy, daily caps, emergency stop, and idempotent publishing-job lifecycle.
- Add private MP4 upload with size limits, owner-scoped listing, content checksum/deduplication, basic container-box checks, and explicit user rights attestation.
- Add YouTube’s official resumable upload adapter, token refresh, private-by-default metadata, and a user-triggered publish flow. Provider uploads are not retried automatically when delivery may be uncertain.
- Add bounded render jobs with persisted duration, output-size, thread, concurrency, and timeout limits; render a rights-confirmed source into a probe-verified 1080×1920 H.264/AAC vertical MP4 and store it as a derived media asset (migration `0012`).
- Add render API endpoints (`/api/v1/render-jobs`) and a Video Library render action with job status/progress display.
- Add local mock-transport tests for YouTube upload and API publish lifecycle; no live provider call was made.
- Add render unit/lifecycle tests plus an optional real-FFmpeg end-to-end test that skips when FFmpeg is absent.
- Add basic Nginx response headers, persistent Compose media path, and configurable media limits.
- Retain explicit implementation gaps for voice/TTS, subtitles, stock/AI visuals, thumbnails, Facebook publishing, autonomous scheduled publishing, analytics, email, memory controls, production deployment, and live provider authorization.
