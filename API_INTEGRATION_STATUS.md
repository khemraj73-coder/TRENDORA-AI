# API Integration Status

| Integration | State | Notes |
|---|---|---|
| TRENDORA AI FastAPI | Foundation | Health endpoint only; no business or publishing APIs yet. |
| Ollama / Qwen | Implemented adapter, provider-dependent | Real HTTP generation endpoint exists; it reports 503 when Ollama is unavailable. |
| YouTube Data API | Not authorized / not implemented | Requires approved Google OAuth setup and user authorization. |
| Google Trends | Not implemented | Provider and usage limitations must be assessed before implementation. |
| Meta Graph API | Not authorized / not implemented | Requires an approved Meta app, Page permissions, and user authorization. |
| SMTP | Not configured / not implemented | No email is sent. Configure server-side credentials only when email support is implemented. |
| Video/media providers | Not implemented | No external media is downloaded or rendered. |

The dashboard must not report a provider as connected until a real authorized integration has been validated.
