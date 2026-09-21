"""Build the frozen Loomark engine sidecar for Tauri to bundle."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "src-tauri" / "sidecars"
WORK_DIR = OUT_DIR / "build"
SPEC = ROOT / "loomark-engine.spec"


def python_exe() -> Path:
    if os.name == "nt":
        venv = ROOT / ".venv" / "Scripts" / "python.exe"
    else:
        venv = ROOT / ".venv" / "bin" / "python"
    return venv if venv.exists() else Path(sys.executable)


def main() -> int:
    py = python_exe()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[sidecar] python: {py}")
    print(f"[sidecar] spec: {SPEC}")

    subprocess.check_call([str(py), "-m", "pip", "install", "pyinstaller>=6.0"])
    cmd = [
        str(py),
        "-m",
        "PyInstaller",
        str(SPEC),
        "--noconfirm",
        "--clean",
        f"--distpath={OUT_DIR}",
        f"--workpath={WORK_DIR}",
    ]
    print("[sidecar]", " ".join(cmd))
    subprocess.check_call(cmd, cwd=str(ROOT))

    exe_name = "loomark-engine.exe" if os.name == "nt" else "loomark-engine"
    built = OUT_DIR / "loomark-engine" / exe_name
    if not built.exists():
        print(f"[sidecar] missing output: {built}", file=sys.stderr)
        return 1
    print(f"[sidecar] built {built}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
