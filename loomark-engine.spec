# PyInstaller spec for the Loomark engine sidecar.
# Build: python scripts/build_sidecar.py

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH)
datas = []
binaries = []
hiddenimports = collect_submodules("engine")

for pkg in (
    "curl_cffi",
    "certifi",
    "lxml",
    "bs4",
    "trafilatura",
    "uvicorn",
    "anyio",
    "starlette",
    "fastapi",
    "pydantic",
    "pydantic_core",
    "httptools",
    "httpx",
    "httpcore",
    "h11",
    "wsproto",
    "websockets",
    "yaml",
    "openai",
    "jiter",
):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        hiddenimports.append(pkg)

hiddenimports += [
    "engine.api.app",
    "engine.main",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "yt_dlp",
]

datas.append((str(ROOT / "engine" / "db" / "schema.sql"), "engine/db"))
plugins_dir = ROOT / "plugins"
if plugins_dir.exists():
    datas.append((str(plugins_dir), "plugins"))

a = Analysis(
    [str(ROOT / "run_sidecar.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["playwright", "tkinter", "matplotlib", "numpy", "pandas", "torch"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="loomark-engine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="loomark-engine",
)
