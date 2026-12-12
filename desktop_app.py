"""TRENDORA AI desktop launcher (Windows app entry point).

Frozen builds (PyInstaller) bundle the FastAPI backend and the built
frontend. On first run the launcher:
- creates a per-user data directory (%LOCALAPPDATA%\\TRENDORA-AI on Windows)
- generates and persists JWT/encryption secrets there
- applies Alembic migrations to a local SQLite database
- starts the API server and opens the dashboard in the default browser
"""

import os
import secrets
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def _resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def _data_dir() -> Path:
    if sys.platform.startswith("win"):
        primary = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TRENDORA-AI"
    elif sys.platform == "darwin":
        primary = Path.home() / "Library" / "Application Support" / "TRENDORA-AI"
    else:
        primary = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "TRENDORA-AI"

    candidates = [primary, Path.home() / "TRENDORA-AI", _resource_root() / "TRENDORA-DATA"]
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return candidate
        except OSError:
            continue
    raise OSError("No writable data directory available for TRENDORA-AI")


def _load_or_create_secret(data_dir: Path, name: str, generator) -> str:
    secret_file = data_dir / f".secret-{name}"
    if secret_file.is_file():
        value = secret_file.read_text(encoding="utf-8").strip()
        if value:
            return value
    value = generator()
    secret_file.write_text(value, encoding="utf-8")
    return value


def _configure_environment() -> Path:
    resource_root = _resource_root()
    data_dir = _data_dir()

    from cryptography.fernet import Fernet

    os.environ.setdefault("APP_ENVIRONMENT", "development")
    os.environ["DATABASE_URL"] = f"sqlite:///{(data_dir / 'trendora.sqlite3').as_posix()}"
    os.environ["MEDIA_STORAGE_PATH"] = str(data_dir / "media")
    os.environ.setdefault(
        "JWT_SECRET",
        _load_or_create_secret(data_dir, "jwt", lambda: secrets.token_urlsafe(48)),
    )
    os.environ.setdefault(
        "TOKEN_ENCRYPTION_KEY",
        _load_or_create_secret(data_dir, "fernet", lambda: Fernet.generate_key().decode()),
    )

    bundled_dist = resource_root / "frontend-dist"
    repo_dist = resource_root / "frontend" / "dist"
    frontend_dist = bundled_dist if bundled_dist.is_dir() else repo_dist
    if frontend_dist.is_dir():
        os.environ["FRONTEND_DIST"] = str(frontend_dist)
    return data_dir


def _run_migrations() -> None:
    resource_root = _resource_root()
    from alembic import command
    from alembic.config import Config

    bundled_ini = resource_root / "alembic.ini"
    repo_ini = resource_root / "backend" / "alembic.ini"
    ini_path = bundled_ini if bundled_ini.is_file() else repo_ini
    config = Config(str(ini_path))
    command.upgrade(config, "head")


def _ensure_std_streams() -> None:
    # Windowed PyInstaller builds have no console: sys.stdout/stderr may be
    # None, which crashes logging-heavy code (uvicorn/alembic). Point them
    # at devnull so the server can start from Explorer/shortcuts.
    for name in ("stdout", "stderr"):
        if getattr(sys, name, None) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def main() -> None:
    _ensure_std_streams()
    port = int(os.environ.get("TRENDORA_PORT", "8000"))
    # Import after env configuration so settings pick up desktop paths.
    # The backend path must be present before Alembic loads env.py.
    sys.path.insert(0, str(_resource_root() / "backend"))
    data_dir = _configure_environment()
    _run_migrations()
    import uvicorn

    from app.main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)

    def _open_when_ready() -> None:
        if os.environ.get("TRENDORA_NO_BROWSER") == "1":
            return
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/v1/health", timeout=2
                ) as response:
                    if response.status == 200:
                        break
            except Exception:
                time.sleep(0.5)
        webbrowser.open(f"http://127.0.0.1:{port}/")

    threading.Thread(target=_open_when_ready, daemon=True).start()
    try:
        server.run()
    except KeyboardInterrupt:
        server.should_exit = True
    except Exception:
        import traceback

        try:
            crash_log = data_dir / "desktop-crash.log"
            crash_log.write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
