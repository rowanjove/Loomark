import json
import os
from pathlib import Path

import pytest

from engine.config import (
    crawler_runtime_options,
    get_data_dir,
    get_engine_token,
    save_settings,
    SCHEMA_VERSION,
)
from engine.db.session import init_db, get_db
from engine.db.repository import Repository
from engine.fetcher.http_fetcher import build_http_fetcher
from engine.frontier.frontier import URLFrontier
from engine.backup import create_backup, restore_backup, delete_project_files, reveal_in_file_manager


def test_schema_version_written(tmp_path):
    db = tmp_path / "v.db"
    init_db(db)
    with get_db(db) as conn:
        ver = conn.execute("PRAGMA user_version").fetchone()[0]
    assert ver == SCHEMA_VERSION


@pytest.mark.asyncio
async def test_job_loop_exception_stays_failed(tmp_path, monkeypatch):
    from engine.scheduler.manager import CrawlJobRunner
    from engine.frontier.frontier import URLFrontier as UF

    db = tmp_path / "job.db"
    init_db(db)
    monkeypatch.setattr("engine.scheduler.manager.get_db", lambda: get_db(db))
    monkeypatch.setattr("engine.scheduler.manager.get_projects_data_dir", lambda: tmp_path / "projects")

    with get_db(db) as conn:
        repo = Repository(conn)
        proj = repo.create_project("fail-status")
        job = repo.create_crawl_job(proj["id"], "boom", {"max_pages": 1})
        job_id = job["id"]
        proj_id = proj["id"]

    def exploding_pop(self, *args, **kwargs):
        raise RuntimeError("simulated loop crash")

    monkeypatch.setattr(UF, "pop_next", exploding_pop)

    runner = CrawlJobRunner(job_id, proj_id, {"preset": "gentle", "max_pages": 1})
    await runner.run(["https://example.com/page"])

    with get_db(db) as conn:
        status = Repository(conn).get_crawl_job(job_id)["status"]
    assert status == "FAILED"


def test_settings_applied_to_fetcher(tmp_path, monkeypatch):
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr("engine.config.SETTINGS_FILE", settings_file)
    save_settings({
        "crawler": {
            "proxy_mode": "custom",
            "proxy_url": "http://127.0.0.1:7890",
            "default_user_agent": "LoomarkTestAgent/1.0",
            "verify_ssl": True,
        }
    })
    opts = crawler_runtime_options()
    assert opts["proxy"] == "http://127.0.0.1:7890"
    assert opts["user_agent"] == "LoomarkTestAgent/1.0"
    assert opts["verify_ssl"] is True
    fetcher = build_http_fetcher(timeout_seconds=5)
    assert fetcher.proxy == "http://127.0.0.1:7890"
    assert fetcher.headers["User-Agent"] == "LoomarkTestAgent/1.0"
    assert fetcher.verify_ssl


def test_frontier_blocks_private_seeds(tmp_path):
    db = tmp_path / "f.db"
    init_db(db)
    with get_db(db) as conn:
        repo = Repository(conn)
        proj = repo.create_project("ssrf")
        job = repo.create_crawl_job(proj["id"], "j", {})
        frontier = URLFrontier(repo, job["id"], proj["id"], allow_private=False)
        added, skipped = frontier.add_seeds([
            "http://127.0.0.1:8765/admin",
            "http://192.168.1.1/",
            "https://example.com/ok",
        ])
        assert added == 1
        assert len(skipped) == 2


@pytest.mark.asyncio
async def test_research_start_requires_running_loop(tmp_path, monkeypatch):
    from engine.ai.research_agent import ResearchAgentManager
    from engine.runtime import set_main_loop
    import asyncio

    db = tmp_path / "r.db"
    init_db(db)
    monkeypatch.setattr("engine.ai.research_agent.get_db", lambda: get_db(db))
    with get_db(db) as conn:
        proj = Repository(conn).create_project("r")

    set_main_loop(asyncio.get_running_loop())
    mgr = ResearchAgentManager()
    task = mgr.start_task(proj["id"], "测试主题", ai_client=None)
    assert task.status in ("INITIALIZING", "FAILED")
    if task.task_id in mgr.running_tasks:
        mgr.stop_task(task.task_id)


def test_api_requires_token():
    from fastapi.testclient import TestClient
    from engine.api.app import app

    token = os.environ.get("LOOMARK_TOKEN") or get_engine_token()
    with TestClient(app) as client:
        denied = client.get("/api/projects")
        assert denied.status_code == 401
        health = client.get("/health")
        assert health.status_code == 200
        ok = client.get("/api/projects", headers={"X-Loomark-Token": token})
        assert ok.status_code == 200
        bad_len = client.get("/api/projects", headers={"X-Loomark-Token": "abc"})
        assert bad_len.status_code == 401


def test_delete_project_removes_snapshots(tmp_path, monkeypatch):
    monkeypatch.setattr("engine.backup.get_projects_data_dir", lambda: tmp_path / "projects")
    proj_id = "proj-del-1"
    snap = tmp_path / "projects" / proj_id / "snapshots"
    snap.mkdir(parents=True)
    (snap / "a.html").write_text("hi", encoding="utf-8")
    delete_project_files(proj_id)
    assert not (tmp_path / "projects" / proj_id).exists()


def test_backup_and_restore_roundtrip(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    (data / "projects").mkdir()
    (data / "backups").mkdir()
    monkeypatch.setenv("LOOMARK_DATA_DIR", str(data))
    monkeypatch.setattr("engine.config.SETTINGS_FILE", data / "settings.json")

    db = data / "loomark.db"
    init_db(db)
    with get_db(db) as conn:
        Repository(conn).create_project("keep-me", "desc")
    (data / "settings.json").write_text(json.dumps({"ai": {"model": "x"}}), encoding="utf-8")
    (data / "projects" / "p1").mkdir()
    (data / "projects" / "p1" / "note.txt").write_text("snap", encoding="utf-8")

    dest = tmp_path / "chosen" / "user-backup.zip"
    archive = Path(create_backup(dest))
    assert archive == dest.resolve() or archive.exists()
    assert archive.exists()

    with get_db(db) as conn:
        Repository(conn).create_project("later")
    restore_backup(archive)
    with get_db(db) as conn:
        names = [p["name"] for p in Repository(conn).list_projects()]
    assert "keep-me" in names
    assert (data / "projects" / "p1" / "note.txt").exists()


def test_reveal_allows_user_chosen_file(tmp_path, monkeypatch):
    chosen = tmp_path / "desktop" / "backup.zip"
    chosen.parent.mkdir()
    chosen.write_text("x", encoding="utf-8")
    monkeypatch.setattr("engine.backup.os.name", "nt")
    monkeypatch.setattr("engine.backup.os.startfile", lambda p: None, raising=False)
    opened = reveal_in_file_manager(str(chosen))
    assert Path(opened) == chosen.parent.resolve()


@pytest.mark.asyncio
async def test_blocked_seeds_fail_job(tmp_path, monkeypatch):
    from engine.scheduler.manager import CrawlJobRunner

    db = tmp_path / "seed.db"
    init_db(db)
    monkeypatch.setattr("engine.scheduler.manager.get_db", lambda: get_db(db))
    monkeypatch.setattr("engine.scheduler.manager.get_projects_data_dir", lambda: tmp_path / "projects")

    with get_db(db) as conn:
        repo = Repository(conn)
        proj = repo.create_project("blocked-seeds")
        job = repo.create_crawl_job(proj["id"], "no-seeds", {"max_pages": 1})
        job_id = job["id"]
        proj_id = proj["id"]

    runner = CrawlJobRunner(job_id, proj_id, {"preset": "gentle", "max_pages": 1})
    await runner.run(["http://127.0.0.1/admin"])

    with get_db(db) as conn:
        status = Repository(conn).get_crawl_job(job_id)["status"]
    assert status == "FAILED"


def test_restore_rejects_running_jobs():
    from fastapi.testclient import TestClient
    from engine.api.app import app

    token = os.environ.get("LOOMARK_TOKEN") or get_engine_token()
    with TestClient(app) as client:
        with get_db() as conn:
            repo = Repository(conn)
            proj = repo.create_project("running-restore")
            job = repo.create_crawl_job(proj["id"], "live", {})
            repo.update_job_status(job["id"], "RUNNING")
        r = client.post(
            "/api/storage/restore",
            json={"path": "missing.zip"},
            headers={"X-Loomark-Token": token},
        )
        assert r.status_code == 400
        assert "正在运行" in str(r.json().get("detail", ""))
