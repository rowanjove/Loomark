import json
import logging
import os
import secrets
import sys
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


def _app_base_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


BASE_DIR = _app_base_dir()
APP_VERSION = "0.1.1"

DEFAULT_PORT = int(os.getenv("LOOMARK_PORT", "8765"))
DEFAULT_HOST = os.getenv("LOOMARK_HOST", "127.0.0.1")

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

CONCURRENCY_PRESETS = {
    "gentle": {
        "max_concurrent": 3,
        "domain_concurrent": 1,
        "domain_delay_ms": 1500,
        "timeout_seconds": 30,
    },
    "balanced": {
        "max_concurrent": 10,
        "domain_concurrent": 3,
        "domain_delay_ms": 500,
        "timeout_seconds": 20,
    },
    "fast": {
        "max_concurrent": 25,
        "domain_concurrent": 6,
        "domain_delay_ms": 100,
        "timeout_seconds": 15,
    }
}

SCHEMA_VERSION = 1
CRAWL_LOG_KEEP = 8000

ALLOWED_ORIGINS = [
    "http://localhost:1420",
    "http://127.0.0.1:1420",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
]


def _platform_user_data_dir() -> Path:
    if os.name == "nt":
        root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(root) / "Loomark"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "loomark"
    return Path.home() / ".local" / "share" / "loomark"


def get_data_dir() -> Path:
    env = os.getenv("LOOMARK_DATA_DIR")
    if env:
        path = Path(env)
    else:
        legacy = BASE_DIR / "data"
        if (legacy / "loomark.db").exists():
            path = legacy
        else:
            path = _platform_user_data_dir()
    path.mkdir(parents=True, exist_ok=True)
    (path / "projects").mkdir(parents=True, exist_ok=True)
    (path / "plugins").mkdir(parents=True, exist_ok=True)
    (path / "logs").mkdir(parents=True, exist_ok=True)
    (path / "backups").mkdir(parents=True, exist_ok=True)
    return path


def get_projects_data_dir() -> Path:
    return get_data_dir() / "projects"


def get_db_path() -> Path:
    return get_data_dir() / "loomark.db"


def get_bundled_plugins_dir() -> Path:
    return BASE_DIR / "plugins"


def get_user_plugins_dir() -> Path:
    return get_data_dir() / "plugins"


def get_log_dir() -> Path:
    return get_data_dir() / "logs"


def get_settings_file() -> Path:
    override = globals().get("SETTINGS_FILE")
    if isinstance(override, Path):
        return override
    return get_data_dir() / "settings.json"


# Tests may monkeypatch this attribute.
SETTINGS_FILE = None
DATA_DIR = None
PROJECTS_DATA_DIR = None
DB_PATH = None
PLUGINS_DIR = None


def get_token_file() -> Path:
    return get_data_dir() / "engine-token"


def get_engine_token() -> str:
    env = os.getenv("LOOMARK_TOKEN", "").strip()
    if env:
        return env
    token_file = get_token_file()
    if token_file.exists():
        existing = token_file.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    token = secrets.token_urlsafe(32)
    token_file.write_text(token, encoding="utf-8")
    try:
        os.chmod(token_file, 0o600)
    except OSError:
        pass
    return token


def setup_logging() -> Path:
    from logging.handlers import RotatingFileHandler

    log_path = get_log_dir() / "engine.log"
    root = logging.getLogger()
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        handler = RotatingFileHandler(
            log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        ))
        root.addHandler(handler)
        if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler) for h in root.handlers):
            stream = logging.StreamHandler()
            stream.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
            root.addHandler(stream)
        root.setLevel(logging.INFO)
    return log_path


def load_settings() -> dict:
    path = get_settings_file()
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            corrupt = path.with_suffix(".json.corrupt")
            try:
                path.replace(corrupt)
                logger.error("settings.json is corrupted; moved to %s", corrupt)
            except Exception:
                logger.exception("Failed to quarantine corrupted settings.json")
            return {}
    return {}


def deep_merge(target: dict, source: dict) -> dict:
    """Recursively merge source into target dictionary, ignoring None values."""
    for k, v in source.items():
        if v is None:
            continue
        if isinstance(v, dict) and isinstance(target.get(k), dict):
            deep_merge(target[k], v)
        else:
            target[k] = v
    return target


def save_settings(data: dict) -> None:
    current = load_settings()
    deep_merge(current, data)
    path = get_settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(current, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def resolve_proxy(crawler: Optional[dict] = None) -> Optional[str]:
    crawler = crawler if crawler is not None else load_settings().get("crawler", {})
    mode = (crawler or {}).get("proxy_mode") or "direct"
    if mode == "custom":
        url = (crawler.get("proxy_url") or "").strip()
        return url or None
    if mode == "system":
        return (
            os.environ.get("HTTPS_PROXY")
            or os.environ.get("HTTP_PROXY")
            or os.environ.get("https_proxy")
            or os.environ.get("http_proxy")
        )
    return None


def crawler_runtime_options() -> Dict[str, Any]:
    crawler = load_settings().get("crawler") or {}
    ua = (crawler.get("default_user_agent") or "").strip() or DEFAULT_USER_AGENT
    verify_ssl = crawler.get("verify_ssl")
    if verify_ssl is None:
        verify_ssl = True
    allow_private = bool(crawler.get("allow_private_network", False))
    return {
        "user_agent": ua,
        "proxy": resolve_proxy(crawler),
        "verify_ssl": bool(verify_ssl),
        "allow_private_network": allow_private,
        "default_preset": crawler.get("default_preset", "balanced"),
    }
