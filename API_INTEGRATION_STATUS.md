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
| Premium TTS (Kokoro) | `kokoro` extra: 82M Apache-licensed model, EN/HI premium voices, auto-selected for EN/HI narration | Requires `pip install -e "backend[kokoro]"` + espeak-ng; first run downloads weights; returns `kokoro_not_configured` otherwise |
| Premium TTS (Chatterbox) | `chatterbox` extra: 500M MIT multilingual model with zero-shot voice cloning from an owned reference clip and exaggeration control; auto-selected when a reference clip is provided | Requires `pip install -e "backend[chatterbox]"` (torch stack; GPU recommended); output is PerTh-watermarked by the upstream model; Nepali is unsupported by Chatterbox (falls back to Piper in auto mode) |
| Piper TTS | Lightweight local narration; the Nepali option; auto-selected for `ne` scripts | Requires `PIPER_BINARY` + `PIPER_VOICE_MODEL`; returns `piper_not_configured` otherwise |
| Whisper subtitles | whisper.cpp SRT transcription converted to ASS (`POST /media-assets/{id}/transcribe-subtitles`) when `WHISPER_BINARY` + `WHISPER_MODEL` are configured | Storyboard ASS burn-in covers script-based captions without Whisper; returns `whisper_not_configured` otherwise |
| XTTS-v2 | Not supported | Weights use the Coqui Public Model License (non-commercial); unsuitable for this commercial SaaS |
| Analytics | YouTube `videos` statistics, Facebook `video_insights`, and YouTube Analytics channel watch-time (scope now requested at OAuth) behind `POST /api/v1/analytics/sync/{job_id}` + scheduled worker sync | Mocked-transport tests; requires authorized account credentials and live provider verification; existing connections must re-consent for the Analytics scope |
| Facebook Page signals | Connected Page posts engagement via Graph API behind `POST /api/v1/trends/discover/facebook` | Requires authorized Page token; only the user's own Page posts are read |
| Pollinations images | AI scene images behind `POST /api/v1/images/generate`, size-capped and provenance-recorded | Free unauthenticated service; verify terms/reliability for production; generated assets labelled `ai_generated` |
| Piper (live-verified) | `piper-tts` extra synthesizes Nepali (ne_NP-google-medium) on this host; UTF-8 stdin fixed | Legacy rhasspy binary fails on newer Nepali voice configs — use the `backend[piper]` extra |
| Google Trends | Optional `pytrends` extra behind `POST /api/v1/trends/discover/google` | Unofficial scraping (rate-limited, may break); labelled `google_trends` with geo/timeframe parameters; not an official Google API |
| Pexels stock media | Search + size-capped download behind `PEXELS_API_KEY` | Requires a free Pexels developer key; downloads restricted to Pexels hosts; assets record Pexels License provenance |
| Password reset / audit | Hashed single-use expiring tokens, generic responses, audit log (migration `0015`) | Reset mail only when SMTP configured; audit retention policy is deployment-configured |
| Local storage | Private user-scoped media volume | Works in local/Compose design; not object storage; backup/retention policy required |

Never report a provider account as connected unless OAuth completed and returned a real authorized account. Mocked adapter tests verify request behavior only; they are not evidence of live API access.
