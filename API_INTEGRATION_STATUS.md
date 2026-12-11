# API Integration Status

| Integration | Implementation | Verification and remaining gate |
|---|---|---|
| TRENDORA AI FastAPI | Authentication, tenant-scoped content/task/trend/publishing/media APIs | Local test suite; production hosting and operational controls not verified |
| Ollama / Qwen | Real HTTP adapter and schema-validated script/storyboard endpoint | Failure behavior tested offline; no Ollama model/server verified in this environment |
| YouTube Data API trends | `videos.list` most-popular discovery and persisted source snapshots | Adapter tests; requires a valid `YOUTUBE_DATA_API_KEY` and applicable quota for live requests |
| Google OAuth | Authorization, callback, channel lookup, encrypted access/refresh credentials | Offline state/token tests; requires Google OAuth client setup, consent configuration, and authorized channel |
| YouTube upload | Official resumable upload endpoint, private by default, streamed MP4, refreshed OAuth access token | Mocked HTTP transport only; requires live Google credentials, upload-enabled channel, API quota and review of provider behavior |
| Meta OAuth | Official OAuth/Page resolution and encrypted Page credentials | Offline tests only; requires Meta app, app review, granted Page scopes and authorized Page |
| Facebook Reels publishing | Resumable Graph API adapter (`video_reels` initialize/transfer/finish) wired into the shared publishing executor | Mocked-transport tests only; requires approved Meta app, granted `pages_manage_posts`, and an authorized Page for live verification |
| SMTP/email | Configurable SMTP service, branded templates, publish notifications, owner test-send endpoint | Requires `SMTP_HOST`/`SMTP_FROM` (and credentials/TLS as applicable); unconfigured servers return `smtp_not_configured` and never claim delivery |
| FFmpeg render | Local bounded transcode to probe-verified 1080×1920 H.264/AAC MP4; owner-only, rights-confirmed source; storyboard ASS subtitle burn-in; Pillow branded thumbnails | Real end-to-end FFmpeg render and thumbnail tests pass on a host with FFmpeg 9.1 installed; skipped otherwise |
| Piper TTS | Local narration WAV generation from script text when `PIPER_BINARY` + `PIPER_VOICE_MODEL` are configured | Requires an installed Piper binary and voice model (Hindi/Nepali coverage depends on the model); returns `piper_not_configured` otherwise |
| Whisper subtitles | Not implemented | Storyboard ASS burn-in covers script-based captions; speech transcription remains future work |
| Analytics | YouTube `videos` statistics and Facebook `video_insights` adapters behind `POST /api/v1/analytics/sync/{job_id}` | Mocked-transport tests; requires authorized account credentials and live provider verification; watch-time/retention need additional scopes not yet requested |
| Google Trends | Not implemented | Evaluate source availability, licensing, and API restrictions before adding |
| Local storage | Private user-scoped media volume | Works in local/Compose design; not object storage; backup/retention policy required |

Never report a provider account as connected unless OAuth completed and returned a real authorized account. Mocked adapter tests verify request behavior only; they are not evidence of live API access.
