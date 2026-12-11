# TRENDORA AI

**Your Vision. Our Intelligence.**

TRENDORA AI is a cloud-first platform for researching content opportunities, creating original social content, and managing authorized publishing workflows.

> **Development status:** this is an in-progress product, not a complete autonomous platform. Authentication (rate-limited, owner RBAC, password reset, audit logs), sourced YouTube + Google Trends discovery, Ollama script/storyboard generation with fact/copyright quality gates and Command Center planning, private media upload plus licensed Pexels stock sourcing, bounded FFmpeg vertical rendering with storyboard subtitle burn-in and thumbnails, multi-engine voiceover (Kokoro/Chatterbox/Piper, when configured) mixed into renders, YouTube and Facebook Reels publishing through one policy-checked executor, scheduled publishing, a worker task executor with autonomous chaining and daily planning, measured analytics auto-sync with insights, memory controls, and SMTP email notifications (including weekly reports) are implemented. Live provider verification still requires approved Google/Meta apps and authorized accounts. See `DEVELOPMENT_STATUS.md`.

## Run locally

Requirements: Python 3.12+ and Node.js 20+.

1. Copy `.env.example` to `.env` and adjust the public settings if needed.
2. Install the backend and apply database migrations:

   ```sh
   python -m venv .venv
   . .venv/bin/activate
   pip install -e "backend[dev]"
   alembic -c backend/alembic.ini upgrade head
   ```

3. Start the API:

   ```sh
   uvicorn app.main:app --app-dir backend --reload
   ```

4. In another terminal, start the frontend:

   ```sh
   cd frontend
   npm install
   npm run dev
   ```

Open the Vite URL printed in the terminal. The frontend reads the API health endpoint at `http://127.0.0.1:8000/api/v1/health` by default. Set `VITE_API_BASE_URL` in `frontend/.env.local` to use another API URL.

Run backend tests with `pytest` from the repository root after installing the development extra. Frontend production assets can be checked with `cd frontend && npm run build`.

SQLite is the default local database. For PostgreSQL, set `DATABASE_URL` to a SQLAlchemy URL such as `postgresql+psycopg://user:password@host/database` in the server environment, then apply Alembic migrations. Keep the actual URL and credentials out of source control.

Set a long random `JWT_SECRET` and a valid Fernet `TOKEN_ENCRYPTION_KEY` in production. The Google/Meta OAuth clients and YouTube Data API key are optional for local startup but required for their real provider workflows. Keep all credentials server-side. Auth endpoints are `/api/v1/auth/register`, `/api/v1/auth/login`, and `/api/v1/auth/me`. Ollama generation is available through the content-script workflow; if Ollama is unavailable, the API reports an error and does not substitute fake output.

The Video Library accepts private MP4 uploads subject to `MAX_VIDEO_UPLOAD_BYTES`; uploads are owner-scoped and require an explicit user rights attestation before rendering or publishing. A confirmed asset can be rendered into a bounded 1080×1920 H.264/AAC MP4 when FFmpeg/ffprobe are installed (`FFMPEG_BINARY`, `FFPROBE_BINARY`); the renderer enforces `RENDER_MAX_DURATION_SECONDS`, `RENDER_TIMEOUT_SECONDS`, `RENDER_MAX_OUTPUT_BYTES`, `RENDER_MAX_CONCURRENCY`, and `RENDER_THREADS`, then validates the output with ffprobe. Storyboard-linked renders burn in ASS subtitles from scene text. Script narration can be synthesized with a local Piper install (`PIPER_BINARY`, `PIPER_VOICE_MODEL`); without them the voiceover endpoint reports `piper_not_configured`. Rendering does not source licensed stock media. The YouTube publish action makes a real provider call when an authorized OAuth account and valid credentials are configured. It is not a mock/dry-run. Do not retry an uncertain provider upload before checking YouTube Studio.

The Docker Compose profile stores the SQLite database and media under its persistent volume. A `.env` file is required by Compose; copy `.env.example` before launching it. Production PostgreSQL, HTTPS, backup/restore, cloud object storage, and live Docker runtime checks remain deployment tasks.

## Configuration and security

`.env.example` contains development defaults. Never commit production credentials. Secrets belong in the deployment environment, not frontend variables. The health endpoint returns public service metadata and does not claim that external services are connected.

## Project continuity

The project plan, architecture, decisions, status, known issues, integration status, test report, and changelog are maintained in the root-level project documents. The Phase 1 ZIP referenced in the initial request was not present in the checkout or workspace when inspected.

## Brand

Founder: Khemraj Bhattarai · Contact: `khemraj73@gmail.com` (configurable with `CONTACT_EMAIL`).
