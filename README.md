# TRENDORA AI

**Your Vision. Our Intelligence.**

TRENDORA AI is a cloud-first platform for researching content opportunities, creating original social content, and managing authorized publishing workflows.

> **Development status:** this repository currently contains the initial application foundation only. Social publishing, trend-provider integrations, video rendering, authentication, and autonomous workflows are not implemented yet. No integrations or analytics are simulated.

## Run locally

Requirements: Python 3.12+ and Node.js 20+.

1. Copy `.env.example` to `.env` and adjust the public settings if needed.
2. Install the backend and apply its initial database migration:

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

Set `JWT_SECRET` to a long random server-side value in production. Authentication endpoints are available at `/api/v1/auth/register`, `/api/v1/auth/login`, and `/api/v1/auth/me`. Ollama generation is available at `/api/v1/ai/generate`; if Ollama is unavailable, the API reports `503` and never substitutes fake output.

## Configuration and security

`.env.example` contains non-secret defaults. Never commit production credentials. Secrets for future integrations belong in the deployment environment, not frontend variables. The current health endpoint returns only public service metadata and does not claim that external services are connected.

## Project continuity

The project plan, architecture, decisions, status, known issues, integration status, test report, and changelog are maintained in the root-level project documents. The Phase 1 ZIP referenced in the initial request was not present in the checkout or workspace when inspected.

## Brand

Founder: Khemraj Bhattarai · Contact: `khemraj73@gmail.com` (configurable with `CONTACT_EMAIL`).
