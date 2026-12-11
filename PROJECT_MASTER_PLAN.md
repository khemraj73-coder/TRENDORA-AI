# TRENDORA AI — Master Plan

## Product direction

Build a secure, cloud-first social media operations platform with transparent AI assistance and user-controlled publishing permissions. Prioritize a verified vertical slice at each milestone; integrations must use official APIs and report unavailable capabilities honestly.

## Phases and acceptance criteria

| Phase | Scope | Exit criteria |
|---|---|---|
| 1. Foundation and branding | Repo setup, brand assets, frontend/backend launch, public configuration, health checks | Documented local start works; API and UI build; tests pass |
| 2. AI brain and agent orchestrator | Validated task contracts, task persistence, bounded orchestration, execution history | Tasks persist and transitions/retries are tested; no unrestricted command execution |
| 3. Trend intelligence | Provider adapters, sourced trend records, scoring and freshness | Measured inputs and AI estimates are distinguishable; unavailable providers are explicit |
| 4. Content strategy and scripts | User objectives, diversity, script/storyboard generation | Validated original content output and user restrictions are tested |
| 5. Voice and video production | Pluggable TTS/media providers, rendering, captions, QC | Reproducible profile-based render and output-quality tests |
| 6. Facebook integration | Official OAuth and authorized Page publishing | Permission, token safety, idempotency, and publishing states tested with approved credentials |
| 7. YouTube integration | Official Google OAuth and upload/metadata workflows | Authorization, upload status, privacy, and retry behavior tested |
| 8. Autonomous scheduling | Modes, permission matrix, schedules, emergency stop | Scheduler obeys limits and cannot grant itself permissions |
| 9. Analytics and learning | Provider-backed metric snapshots and bounded memory retrieval | Missing metrics stay missing; user export/deletion verified |
| 10. Email and notifications | Configurable SMTP, branded notifications, delivery state | No delivery success is reported without SMTP acceptance |
| 11. Security and deployment | Authentication, roles, secrets, migrations, backups, containers | Threat-focused tests and documented recovery/deployment procedures |
| 12. System verification | Integration, accessibility, load/reliability checks and completion matrix | Reproducible launch and test report; remaining external approvals listed |

## Sequencing

Phases 2–5 depend on Phase 1. Publishing integrations (6–7) depend on the content/video workflow and external platform authorization. Autonomous scheduling (8) depends on explicit permissions and tested publishing jobs. Analytics/learning (9) depends on provider-backed publishing history. Email (10) can be developed independently after configuration/security foundations. Deployment hardening and end-to-end verification follow the corresponding modules.

## Current boundary

The initial repository had no Phase 1 archive contents; it contained only a minimal README. The app now has a working foundation, authentication with rate limiting, user-controlled publishing policy, Google/Meta OAuth, real YouTube/Facebook publishing adapters behind one policy-checked executor, scheduled publishing and trend-research task execution in the worker, persistent trend history, Ollama script generation and a Command Center planner, private media upload, bounded probe-verified FFmpeg rendering with storyboard subtitle burn-in and thumbnails, Piper voiceover generation, measured analytics sync, memory controls, and SMTP email notifications. Remaining work is external-gate verification (live provider approvals/credentials, Piper voice models, Whisper) and production deployment hardening rather than treating this vertical slice as complete.

No Google or Meta credentials, authorized production accounts, production services, or provider quotas were available for live verification. Current delivery status is in `DEVELOPMENT_STATUS.md`; external integration status is in `API_INTEGRATION_STATUS.md`.
