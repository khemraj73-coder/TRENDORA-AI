# TRENDORA AI — Windows local setup (idempotent helper)
# Run from the repository root:  powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

Write-Host "== Python ==" -ForegroundColor Cyan
py -3.13 --version
if (-not (Test-Path .venv)) { py -3.13 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e "backend[dev]"

Write-Host "== Optional engines (uncomment as needed) ==" -ForegroundColor Cyan
Write-Host "# .\.venv\Scripts\python.exe -m pip install -e `"backend[piper]`"     # Nepali voice (download ne_NP voice separately, see SETUP.md)"
Write-Host "# .\.venv\Scripts\python.exe -m pip install -e `"backend[google]`"    # Google Trends (unofficial pytrends)"
Write-Host "# Python 3.12 venv required for Kokoro:  py -3.12 -m venv .venv312; .\.venv312\Scripts\python.exe -m pip install -e `"backend[kokoro]`" (+ espeak-ng)"

Write-Host "== Environment ==" -ForegroundColor Cyan
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host ".env created from .env.example — set JWT_SECRET and TOKEN_ENCRYPTION_KEY:"
    Write-Host "  .\.venv\Scripts\python.exe -c `"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())`""
} else {
    Write-Host ".env already exists (kept)."
}

Write-Host "== Database ==" -ForegroundColor Cyan
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head

Write-Host "== Frontend ==" -ForegroundColor Cyan
Push-Location frontend
npm install
npm run build
Pop-Location

Write-Host "Done. Start API:  .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload" -ForegroundColor Green
Write-Host "Start UI:    cd frontend; npm run dev" -ForegroundColor Green
