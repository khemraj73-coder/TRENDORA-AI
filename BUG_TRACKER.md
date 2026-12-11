# Bug Tracker

## Known issues and release blockers

- **Scheduled publishing does not execute automatically.** The worker refreshes YouTube trends only. A future durable worker must recheck policy, account status, schedule, and idempotency before provider calls.
- **Uncertain YouTube upload delivery requires manual review.** Provider timeout after upload starts may mean the video was accepted; such jobs are not retried automatically. Check the channel before a manual recovery.
- **No independent rights/license verification.** The current checkbox is a user attestation; it does not validate the claim.
- **No media rendering or media QC.** MP4 uploads receive basic top-level ISO BMFF box checks, not full decode, resolution, duration, audio, subtitle, or codec verification.
- **No live provider verification.** Google/Meta OAuth, trend discovery, and upload require provider credentials and approved accounts that are not configured in the environment.
- **Docker runtime unverified.** Docker Compose CLI/plugin was unavailable. YAML parsing is not equivalent to container startup.
- **Starlette/httpx test-client deprecation warning.** Backend tests pass, but upstream recommends moving to `httpx2` when compatible with the project's pinned dependency ranges.
- **Some dashboard navigation remains a placeholder.** Analytics, memory controls, notifications, and agent execution are not functional yet and are marked as incomplete.

No confirmed duplicate-publish or cross-tenant exposure was observed in the offline test suite. Re-run security and migration checks before each production deployment.
