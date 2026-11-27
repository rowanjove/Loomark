import json
import logging
import os
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from engine.config import get_data_dir, get_db_path, get_projects_data_dir, get_settings_file
from engine.db.session import get_db

logger = logging.getLogger(__name__)


def _safe_under(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return candidate.resolve() == root.resolve()


def checkpoint_db() -> None:
    db_path = get_db_path()
    if not db_path.exists():
        return
    with get_db(db_path) as conn:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")


def create_backup(dest_path: Optional[Path] = None) -> str:
    """Zip settings, SQLite files, and project snapshots into a backup archive."""
    data_dir = get_data_dir()
    backup_dir = data_dir / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    if dest_path is None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest_path = backup_dir / f"loomark_backup_{stamp}.zip"
    else:
        dest_path = Path(dest_path).expanduser()
        if dest_path.suffix.lower() != ".zip":
            dest_path = dest_path.with_suffix(".zip")
        dest_path.parent.mkdir(parents=True, exist_ok=True)

    checkpoint_db()

    with zipfile.ZipFile(dest_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps({
            "app": "loomark",
            "created_at": datetime.now().isoformat(),
            "format": 1,
        }, ensure_ascii=False, indent=2))
        db_path = get_db_path()
        for extra in ("", "-wal", "-shm"):
            candidate = Path(str(db_path) + extra) if extra else db_path
            if candidate.exists():
                zf.write(candidate, arcname=candidate.name)
        settings = get_settings_file()
        if settings.exists():
            zf.write(settings, arcname="settings.json")
        projects = get_projects_data_dir()
        if projects.exists():
            for file in projects.rglob("*"):
                if file.is_file():
                    zf.write(file, arcname=str(Path("projects") / file.relative_to(projects)))

    return str(dest_path)


def restore_backup(zip_path: Path) -> str:
    """Replace local data from a backup zip. Caller should restart the engine afterwards."""
    zip_path = Path(zip_path)
    if not zip_path.exists() or not zipfile.is_zipfile(zip_path):
        raise ValueError("无效的备份文件")

    data_dir = get_data_dir()
    staging = data_dir / "_restore_staging"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ".." in Path(name).parts:
                raise ValueError("备份文件包含不安全路径")
            zf.extract(info, staging)

    checkpoint_db()

    db_src = staging / "loomark.db"
    if db_src.exists():
        for extra in ("", "-wal", "-shm"):
            target = Path(str(get_db_path()) + extra) if extra else get_db_path()
            if target.exists():
                target.unlink()
        shutil.copy2(db_src, get_db_path())
        for extra in ("-wal", "-shm"):
            src = staging / f"loomark.db{extra}"
            if src.exists():
                shutil.copy2(src, Path(str(get_db_path()) + extra))

    settings_src = staging / "settings.json"
    if settings_src.exists():
        shutil.copy2(settings_src, get_settings_file())

    projects_src = staging / "projects"
    projects_dst = get_projects_data_dir()
    if projects_src.exists():
        if projects_dst.exists():
            shutil.rmtree(projects_dst, ignore_errors=True)
        shutil.copytree(projects_src, projects_dst)

    shutil.rmtree(staging, ignore_errors=True)
    return str(data_dir)


def delete_project_files(project_id: str) -> None:
    if not project_id or "/" in project_id or "\\" in project_id or ".." in project_id:
        raise ValueError("Invalid project id")
    target = (get_projects_data_dir() / project_id).resolve()
    if not _safe_under(get_projects_data_dir(), target):
        raise ValueError("Unsafe project path")
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)


def reveal_in_file_manager(path: str) -> str:
    raw = (path or "").strip()
    if not raw or ".." in Path(raw).parts:
        raise ValueError("非法路径")
    target = Path(raw).expanduser().resolve()
    if not target.exists():
        raise FileNotFoundError("路径不存在")
    folder = target if target.is_dir() else target.parent
    if os.name == "nt":
        os.startfile(folder)  # type: ignore[attr-defined]
    elif os.name == "posix":
        opener = "open" if os.uname().sysname == "Darwin" else "xdg-open"
        os.spawnlp(os.P_NOWAIT, opener, opener, str(folder))
    return str(folder)
