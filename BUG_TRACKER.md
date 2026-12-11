# Bug Tracker

## Known issues and release blockers

- **Agent executor covers six task types** with an autonomous trend→script→quality→voice chain for eligible users; remaining types (audience, strategy, storyboard, subtitle, thumbnail, publish, learning) stay queued for explicit transitions or their dedicated pipelines. Fact-check results are model estimates, not verified accuracy. Render/publish in the chain still require explicit jobs/assets.
- **Google Trends uses unofficial pytrends scraping.** It is rate-limited, may break without notice, and is labelled as such in stored records; there is no official public API used here.
- **Render execution is synchronous.** Render jobs run inside the API process threadpool with a per-process concurrency slot; a durable multi-instance render queue is still required.
- **Uncertain YouTube upload delivery requires manual review.** Provider timeout after upload starts may mean the video was accepted; such jobs are not retried automatically. Check the channel before a manual recovery.
- **No independent rights/license verification.** The current checkbox is a user attestation; it does not validate the claim.
- **Premium TTS engines are not installed by default.** Kokoro/Chatterbox are optional extras with heavy torch stacks; without them narration falls back according to the selected engine and reports `<engine>_not_configured`. Nepali narration is Piper-only (lower quality) because Kokoro/Chatterbox do not support `ne`. Piper Nepali synthesis is live-verified on the dev host via the `backend[piper]` extra (the legacy rhasspy binary fails on newer Nepali voice configs).
- **Whisper base model mis-handles Nepali script.** The pipeline (whisper.cpp + SRT→ASS) is verified end-to-end, but `ggml-base` transcribed Nepali speech into Arabic script; use a larger model (small/medium+) for accurate Nepali transcripts.
- **Watch-time is channel-level only.** The Analytics scope is now requested at OAuth and channel totals (estimated minutes, average view duration) are snapshotted alongside per-video metrics; per-video retention curves are not fetched.
- **No live provider verification.** Google/Meta OAuth, trend discovery, and upload require provider credentials and approved accounts that are not configured in the environment.
- **Docker runtime unverified.** Docker Compose CLI/plugin was unavailable. YAML parsing is not equivalent to container startup.
- **Starlette/httpx test-client deprecation warning.** Backend tests pass, but upstream recommends moving to `httpx2` when compatible with the project's pinned dependency ranges.
- **Auth rate limiting is DB-backed** (`rate_limit_buckets`) so instances sharing a database coordinate; it fails open on database errors by design.

No confirmed duplicate-publish or cross-tenant exposure was observed in the offline test suite. Re-run security and migration checks before each production deployment.
