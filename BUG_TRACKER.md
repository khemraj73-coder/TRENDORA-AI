# Bug Tracker

## Known issues and release blockers

- **Agent executor covers six task types.** `trend_research`, `script_writing`, `fact_check`, `copyright_check`, `voice_generation`, and `video_render` execute in the worker through the same services as the API; remaining types (audience, strategy, storyboard, subtitle, thumbnail, publish, learning) stay queued for explicit transitions or their dedicated pipelines. Fact-check results are model estimates, not verified accuracy. The daily planner only seeds trend research — full autonomous daily content planning is not implemented.
- **Render execution is synchronous.** Render jobs run inside the API process threadpool with a per-process concurrency slot; a durable multi-instance render queue is still required.
- **Uncertain YouTube upload delivery requires manual review.** Provider timeout after upload starts may mean the video was accepted; such jobs are not retried automatically. Check the channel before a manual recovery.
- **No independent rights/license verification.** The current checkbox is a user attestation; it does not validate the claim.
- **Premium TTS engines are not installed by default.** Kokoro/Chatterbox are optional extras with heavy torch stacks; without them narration falls back according to the selected engine and reports `<engine>_not_configured`. Nepali narration is Piper-only (lower quality) because Kokoro/Chatterbox do not support `ne`.
- **Analytics lacks watch-time/retention.** Those metrics need the YouTube Analytics API scope (`yt-analytics.readonly`), which is not currently requested during OAuth.
- **No live provider verification.** Google/Meta OAuth, trend discovery, and upload require provider credentials and approved accounts that are not configured in the environment.
- **Docker runtime unverified.** Docker Compose CLI/plugin was unavailable. YAML parsing is not equivalent to container startup.
- **Starlette/httpx test-client deprecation warning.** Backend tests pass, but upstream recommends moving to `httpx2` when compatible with the project's pinned dependency ranges.
- **Auth rate limiting is per-process memory.** It resets on restart and does not coordinate across instances; a shared store is required at scale.

No confirmed duplicate-publish or cross-tenant exposure was observed in the offline test suite. Re-run security and migration checks before each production deployment.
