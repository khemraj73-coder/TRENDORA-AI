# Architecture

## Current foundation

```text
Browser (React + TypeScript + Vite + Tailwind)
            │ HTTP / JSON, configurable API base URL
            ▼
FastAPI service (Pydantic settings, versioned /api/v1 routes)
            ├── SQLAlchemy models and Alembic migrations
            └── SQLite locally / PostgreSQL in production
```

The browser is an untrusted client. Only public, non-secret settings may be exposed to it. Provider credentials and future OAuth tokens must remain server-side. The API has a configurable CORS allowlist, separate liveness/readiness endpoints, and does not embed credentials or pretend an integration is connected.

The initial persistence schema covers users and profiles, bounded agent task records, sourced trend observations, and user memory entries. Run Alembic migrations explicitly; application startup does not create or alter tables.

## Target modular services

- **API/application:** FastAPI routes and schemas; domain services own business rules.
- **Persistence:** SQLAlchemy repositories and Alembic migrations; SQLite for local development and PostgreSQL for production.
- **Orchestration:** validated, bounded agent task contracts; durable execution state, deadlines, logs, retries, and idempotency.
- **Providers:** explicit adapters for LLMs, trend sources, SMTP, media, and official social APIs. Provider results preserve source/time/confidence and distinguish measured values from estimates.
- **Workers:** separately scalable scheduler and video-rendering workers; resource-limited jobs and persistent task state.
- **Web UI:** typed API client and reusable accessible components; unavailable provider data is shown as unavailable, not zero or fabricated.

## Trust and safety boundaries

Agents cannot run unrestricted system commands. Publishing requires user-authorized accounts and permissions. Autonomous operation must obey immutable user-configured limits and emergency stop. Media provenance and API terms must be recorded before production publishing.

## Current limitations

Authentication, agent execution, provider adapters, rendering, social publishing, scheduling, and analytics are not implemented. See the project plan for milestones.
