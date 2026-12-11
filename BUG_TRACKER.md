# Bug Tracker

## Known issues and release blockers

- **Agent executor covers trend research only.** Queued tasks of other types remain queued for explicit API transitions; there is no general autonomous executor loop yet.
- **Render execution is synchronous.** Render jobs run inside the API process threadpool with a per-process concurrency slot; a durable multi-instance render queue is still required.
- **Uncertain YouTube upload delivery requires manual review.** Provider timeout after upload starts may mean the video was accepted; such jobs are not retried automatically. Check the channel before a manual recovery.
- **No independent rights/license verification.** The current checkbox is a user attestation; it does not validate the claim.
- **Voiceover is generated separately from renders.** Piper narration WAVs are stored as assets, but automatic narration mixing into rendered videos and Whisper transcription are not implemented.
- **Analytics lacks watch-time/retention.** Those metrics need the YouTube Analytics API scope (`yt-analytics.readonly`), which is not currently requested during OAuth.
- **No live provider verification.** Google/Meta OAuth, trend discovery, and upload require provider credentials and approved accounts that are not configured in the environment.
- **Docker runtime unverified.** Docker Compose CLI/plugin was unavailable. YAML parsing is not equivalent to container startup.
- **Starlette/httpx test-client deprecation warning.** Backend tests pass, but upstream recommends moving to `httpx2` when compatible with the project's pinned dependency ranges.
- **Auth rate limiting is per-process memory.** It resets on restart and does not coordinate across instances; a shared store is required at scale.

No confirmed duplicate-publish or cross-tenant exposure was observed in the offline test suite. Re-run security and migration checks before each production deployment.
