# API Integration Status

| Integration | Implementation | Verification and remaining gate |
|---|---|---|
| TRENDORA AI FastAPI | Authentication, tenant-scoped content/task/trend/publishing/media APIs | Local test suite; production hosting and operational controls not verified |
| Ollama / Qwen | Real HTTP adapter and schema-validated script/storyboard endpoint | Failure behavior tested offline; no Ollama model/server verified in this environment |
| YouTube Data API trends | `videos.list` most-popular discovery and persisted source snapshots | Adapter tests; requires a valid `YOUTUBE_DATA_API_KEY` and applicable quota for live requests |
| Google OAuth | Authorization, callback, channel lookup, encrypted access/refresh credentials | Offline state/token tests; requires Google OAuth client setup, consent configuration, and authorized channel |
| YouTube upload | Official resumable upload endpoint, private by default, streamed MP4, refreshed OAuth access token | Mocked HTTP transport only; requires live Google credentials, upload-enabled channel, API quota and review of provider behavior |
| Meta OAuth | Official OAuth/Page resolution and encrypted Page credentials | Offline tests only; requires Meta app, app review, granted Page scopes and authorized Page |
| Facebook Reels publishing | Not implemented | No publishing executor; do not treat OAuth connection as publishing availability |
| SMTP/email | Not implemented | No email is sent or reported as delivered |
| FFmpeg/TTS/Whisper | Not implemented | No render or voice pipeline; media upload is not video production |
| Analytics | Not implemented | No platform analytics API reads or fabricated metric values |
| Google Trends | Not implemented | Evaluate source availability, licensing, and API restrictions before adding |
| Local storage | Private user-scoped media volume | Works in local/Compose design; not object storage; backup/retention policy required |

Never report a provider account as connected unless OAuth completed and returned a real authorized account. Mocked adapter tests verify request behavior only; they are not evidence of live API access.
