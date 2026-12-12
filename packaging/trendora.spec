# PyInstaller spec — TRENDORA AI desktop app (Windows onedir build).
# Build:  .\.venv\Scripts\pyinstaller packaging\trendora.spec --noconfirm
import os

from PyInstaller.utils.hooks import collect_submodules

BACKEND_DIR = os.path.join(SPECPATH, "..", "backend")

datas = [
    ("../frontend/dist", "frontend-dist"),
    ("../backend/alembic", "alembic"),
    ("../backend/alembic.ini", "."),
]

hiddenimports = []
hiddenimports += collect_submodules("app")
hiddenimports += ["app.main", "app.config", "app.models"]
hiddenimports += [
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.lifespan.on",
    "sqlalchemy.dialects.sqlite",
    "aiosqlite",
]

a = Analysis(
    ["../desktop_app.py"],
    pathex=[BACKEND_DIR],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "torch",
        "transformers",
        "kokoro",
        "chatterbox",
        "piper_tts",
        "pandas",
        "pytrends",
        "playwright",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TRENDORA-AI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon="icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="TRENDORA-AI",
)
