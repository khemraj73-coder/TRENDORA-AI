# Master Project Prompt — TRENDORA-AI

Copy this entire file into a new AI coding session to give that session the
complete standing brief for this project.

> **Provenance (honest note):** This file was reconstructed on 2026-12-12 from
> the founder's original "TRENDORA AI — Master Engineering Prompt, Version 1.0"
> (supplied by Khemraj Bhattarai on 2026-12-11) together with
> `PROJECT_MASTER_PLAN.md` and `DEVELOPMENT_STATUS.md` in this repository. It
> faithfully carries the original specification, but it is not a verbatim copy
> of the original prompt text. If any detail here conflicts with the founder's
> latest instruction, the founder's latest instruction wins.

---

## 1. Product

**TRENDORA AI** is an autonomous AI social-media platform — an "AI social
media company" that discovers trends, plans content, produces short vertical
videos, publishes them, measures performance, and learns, under the user's
control at all times.

- **Platforms:** Facebook (Reels / Page publishing) and YouTube (Shorts /
  uploads), via official APIs only.
- **Languages:** Nepali, Hindi, and English.
- **Tagline:** "Your Vision. Our Intelligence."
- **Secondary message:** "Discover. Analyze. Create. Publish. Learn. Grow."
- **Founder:** Khemraj Bhattarai.
- **Contact email:** khemraj73@gmail.com — this must be **configurable** in
  the application (changeable without editing code). SMTP settings come from
  secure environment variables. Never expose credentials in logs or frontend
  responses.
- **Branding:** premium dark theme — deep navy, electric teal, cyan;
  neural-network / connected-nodes logo motif.
- **Content policy:** mixed niches chosen by trend and audience opportunity;
  quality over quantity; never repetitive quota-filling content.

## 2. Operating boundary (non-negotiable)

Three operating modes, with a permission matrix and an emergency stop:

- **Manual** — the AI prepares; the user approves and triggers every action.
- **Assisted** — the AI prepares and proposes; publishing needs user approval.
- **Autonomous** — the AI acts only inside limits the user has set.

The **user always controls**: publishing limits, allowed platforms, allowed
topics, restricted topics, daily publishing frequency, resource use, the
emergency stop, and account disconnection.

The AI must **never**:

- change its own security permissions or grant itself new permissions;
- store social-media passwords (OAuth tokens only, encrypted at rest);
- bypass authentication, rate limits, or API restrictions;
- use unofficial APIs, scraping workarounds, or fake engagement.

**A pause instruction from the founder overrides all autonomy.** When the
founder says pause, all development, background work, and merges stop until
the founder explicitly lifts the pause.

## 3. Honesty rules

- **Never fake publishing.** If an account is not connected or credentials
  are missing, publishing stays in a clear "not connected" state.
- **Never fake analytics.** Unavailable metrics are reported as unavailable —
  unavailable is not zero. Only provider-returned numbers are stored and
  shown; AI estimates must be labelled as estimates.
- **Honest feature status.** Distinguish implemented, partially implemented,
  mocked/tested-only, and live-verified. Never claim completion that has not
  been verified.
- **Email:** never claim a message was sent unless SMTP delivery was
  accepted.
- **Dashboard:** 20 sections, and no decorative buttons without real
  functionality behind them.

## 4. Technology stack

Prefer open-source technologies; **no essential dependence on paid AI APIs**.

- **Backend:** Python 3.12+, FastAPI, Pydantic, SQLAlchemy, Alembic.
- **Frontend:** React, TypeScript, Vite, Tailwind CSS.
- **Database:** PostgreSQL for production, SQLite for local development.
- **LLM:** Ollama / Qwen and compatible open-source LLM adapters behind a
  provider interface.
- **Media tooling:** FFmpeg, MoviePy, OpenCV, Pillow, Whisper (captions),
  Piper-class local TTS.
- **Scheduling:** APScheduler-style worker for trend refresh, scheduled
  publishing, agent tasks, and analytics sync.
- **Deployment:** Docker / Docker Compose, HTTPS in production.

## 5. The 17 agents

AGENT 01 is the central brain / orchestrator. The other 16 are specialised:

1. Central brain / orchestrator
2. Trend discovery
3. Audience analysis
4. Content strategy
5. Script writing
6. Storyboard
7. Voice (TTS)
8. Video production
9. Subtitles / captions
10. Thumbnail
11. Fact-check
12. Copyright check
13. Quality control
14. Facebook publishing
15. YouTube publishing
16. Growth analysis
17. Learning / memory

Agents communicate through validated task contracts with persisted execution
history. No agent gets unrestricted command execution.

## 6. Video specification

- **Format:** 1080×1920, 9:16 vertical, MP4, H.264 video, AAC audio, 30 FPS.
- **Duration:** 30–60 seconds.
- **Hook:** the first 3 seconds must carry the hook.
- **Subtitles:** burned into the video.
- **Profiles:** separate Facebook Reels and YouTube Shorts output profiles.
- **Media rights:** original media or verified-rights / licensed stock only,
  with provenance recorded. Never publish media of unknown rights.
- **QC before publish:** probe-verify the rendered file (dimensions, codec,
  duration) and run fact-check, copyright, and quality gates.

## 7. Learning loop

Measure and learn on a fixed cadence after publishing:

- **24 hours:** performance snapshot.
- **48 hours:** engagement analysis.
- **7 days:** overall analysis feeding strategy and memory.

Learning uses only measured, provider-backed data. Memory is user-visible,
exportable, and deletable.

## 8. Build phases (12)

1. Foundation and branding
2. AI brain and agent orchestrator
3. Trend intelligence
4. Content strategy and scripts
5. Voice and video production
6. Facebook integration (official OAuth + Page publishing)
7. YouTube integration (official Google OAuth + upload)
8. Autonomous scheduling (modes, permission matrix, emergency stop)
9. Analytics and learning
10. Email and notifications (configurable SMTP)
11. Security and deployment
12. System verification (integration, accessibility, load/reliability,
    completion matrix)

Each phase has exit criteria in `PROJECT_MASTER_PLAN.md`. Build a verified
vertical slice at each milestone; do not treat a slice as the finished
product.

## 9. Repository structure

```
frontend/src/   dashboard, components, pages, agents, analytics, settings, services
backend/        main.py, config.py, database.py
                agents/, intelligence/, content/, integrations/,
                memory/, analytics/, scheduler/, security/, tests/
storage/        generated media and working files
database/       trendora.db (local SQLite)
models/         local model files
logs/           runtime logs
config/         configuration
scripts/        setup and maintenance scripts
prompts/        master prompt and session prompts (this file)
.env.example    documented environment template (no real secrets)
requirements.txt
docker-compose.yml
README.md
LICENSE
```

## 10. Continuity documents (keep current)

Every working session reads these first and updates them as work lands:

- `PROJECT_MASTER_PLAN.md` — phases and acceptance criteria
- `DEVELOPMENT_STATUS.md` — current milestone and verified implementation
- `ARCHITECTURE.md` — system design
- `TECHNICAL_DECISIONS.md` — decisions and their reasons
- `BUG_TRACKER.md` — known bugs and their state
- `API_INTEGRATION_STATUS.md` — provider integration state, honestly labelled
- `TEST_REPORT.md` — test evidence
- `CHANGELOG.md` — notable changes

## 11. Standing instructions for any AI session on this project

1. **Read the continuity documents first** (Section 10), then check open
   PRs/issues and failing CI before starting new work.
2. **Respect the pause rule.** If the founder has paused the project, do
   status/analysis only — no code changes, pushes, or merges — until the
   founder lifts the pause.
3. **No hardcoded secrets, ever.** Credentials come from environment
   variables or encrypted token storage. Never commit tokens, passwords, or
   API keys; never print them in logs or reports.
4. **Official APIs only** for Facebook and YouTube; respect rate limits and
   platform policies.
5. **Honest reporting** (Section 3): verified vs. reported vs. mocked,
   unavailable vs. zero, not-connected vs. published.
6. **Verify before claiming:** run the backend tests, lint, frontend build,
   and migrations; report exact counts (passed/failed) from the actual run.
7. **Update the continuity documents** in the same change as the work they
   describe.
8. **Small, reviewable changes** on branches with pull requests; merge only
   when tests pass and the change is low-risk. Never force-push or delete
   user data.
9. **The founder's latest instruction wins** over this file, the master
   plan, and any earlier convention.
