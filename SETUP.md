# TRENDORA AI — Setup Guide

This guide covers local development setup on Windows (PowerShell) and the
optional engines. Production deployment is covered in `README.md` (Docker).

## 1. Core requirements

- Python 3.12+ (3.13 works for the core app; **Kokoro requires < 3.13**, use a
  Python 3.12 venv for the premium Kokoro engine — see below)
- Node.js 20+
- FFmpeg + ffprobe on PATH (rendering/thumbnails)
- Ollama (optional, for script generation): <https://ollama.com>

## 2. Backend

```powershell
cd trendora-ai
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e "backend[dev]"
Copy-Item .env.example .env   # then edit secrets (JWT_SECRET, TOKEN_ENCRYPTION_KEY)
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload
```

`TOKEN_ENCRYPTION_KEY` must be a Fernet key:
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.

## 3. Frontend

```powershell
cd frontend
npm install
npm run dev
```

## 4. Optional voice engines

| Engine | Install | Needs | Env |
|---|---|---|---|
| Piper (Nepali) | `pip install -e "backend[piper]"` | `ne_NP-google-medium.onnx` (+`.json`) from <https://huggingface.co/rhasspy/piper-voices/tree/main/ne/ne_NP/google/medium> | `PIPER_BINARY=<venv>\Scripts\piper.exe`, `PIPER_VOICE_MODEL=<path>\ne_NP-google-medium.onnx` |
| Kokoro (EN/HI premium) | Python 3.12 venv: `pip install -e "backend[kokoro]"` | espeak-ng installed; first run downloads model weights. On Windows install CPU torch first to avoid the multi-GB CUDA bundle: `pip install torch --index-url https://download.pytorch.org/whl/cpu` | auto-selected for EN/HI |
| Chatterbox (cloning) | `pip install -e "backend[chatterbox]"` | GPU recommended (torch stack); reference wav clip for cloning | auto-selected when a reference clip is given |

The legacy rhasspy Windows binary does **not** support newer Piper voice
configs (e.g. the retrained Nepali voice) — use the `piper-tts` Python
package (`backend[piper]`) and point `PIPER_BINARY` at its `piper.exe`.

## 5. Optional Whisper transcription

Download a whisper.cpp Windows build and a model
(`ggml-base.bin` is a good multilingual default), then set:

```dotenv
WHISPER_BINARY=C:\path\to\whisper-cli.exe
WHISPER_MODEL=C:\path\to\ggml-base.bin
```

## 6. Optional integrations (require your own accounts/keys)

| Integration | Env vars | Notes |
|---|---|---|
| YouTube trends/upload/analytics | `YOUTUBE_DATA_API_KEY`, `GOOGLE_CLIENT_ID/SECRET` | Uploads need OAuth consent incl. `yt-analytics.readonly` for watch-time |
| Facebook Reels/signals | `META_CLIENT_ID/SECRET` | Requires approved Meta app + Page |
| Pexels stock | `PEXELS_API_KEY` | Free developer key from pexels.com/api |
| SMTP email | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS` | Without it the API reports `smtp_not_configured` |
| Google Trends | `pip install -e "backend[google]"` | Unofficial pytrends; rate-limited |

## 7. PostgreSQL (production)

Set `DATABASE_URL=postgresql+psycopg://user:password@host:5432/dbname`, run
`alembic upgrade head`, and keep the SQLite file only for local development.

## 8. Verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check backend
cd frontend; npm run build
```
