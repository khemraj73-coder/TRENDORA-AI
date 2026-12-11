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
- Add the official Facebook Reels resumable-upload adapter and route both platforms through one shared, policy-checked publishing executor.
- Add a scheduled publishing worker: due queued jobs execute within saved permissions, defer on emergency stop/daily cap, and never auto-retry uncertain deliveries. Add a trend-research agent-task executor.
- Add measured analytics sync (YouTube statistics / Facebook video insights), owner-scoped memory CRUD/export, and branded SMTP email notifications with honest not-configured reporting.
- Add storyboard ASS subtitle burn-in, branded thumbnail generation, Piper script voiceovers, a Command Center natural-language planner, and per-client auth rate limiting.
- Add multi-engine premium TTS: Kokoro-82M (Apache) for EN/HI, Chatterbox Multilingual (MIT) zero-shot voice cloning from an owned reference clip, and Piper as the lightweight/Nepali engine, with automatic per-language selection and honest not-configured errors per engine.
- Add narration mixing: render jobs accept an optional owned voiceover asset whose audio replaces the source track (migration `0014`).
- Add whisper.cpp transcription to ASS subtitles behind `WHISPER_BINARY`/`WHISPER_MODEL` configuration.
- Extract script generation into a shared service used by the API and worker; add model-assisted fact-check and deterministic duplicate/copyright checks, block publishing of flagged scripts, and execute `script_writing`/`fact_check`/`copyright_check` tasks in the worker executor.
- Extract render and voiceover execution into shared services; the worker executor now also runs `voice_generation` and `video_render` tasks, and a guarded daily planner seeds one trend-research task per eligible autonomous user per day.
- Add Google Trends interest measurement (optional pytrends extra, labelled unofficial), Pexels licensed stock search/download, analytics auto-sync with insights/audience endpoints, an autonomous trend→script→quality→voice task chain, password reset with audit logging, owner-role RBAC on sensitive actions, weekly email reports, and Audience/Security/About dashboard pages.
- Add Facebook Page post engagement signals, YouTube Analytics watch-time channel snapshots (new OAuth scope), a deterministic learning cycle stored as unverified agent memory, Pollinations AI scene-image generation, DB-backed auth rate limiting, JWT token-version revocation with password change, and a light theme toggle.
- Retain explicit implementation gaps for automated strategy adjustment, production deployment, and live provider authorization. XTTS-v2 is excluded because its weights are non-commercial only.
