"""Tests for the standalone dashboard entry point."""

from __future__ import annotations

from fastapi.testclient import TestClient

from ui.api import app_from_config


def test_app_from_config_serves_api_and_dashboard(tmp_path, monkeypatch):
    config = tmp_path / "config.yaml"
    config.write_text(f"storage:\n  db_path: '{tmp_path / 'tracker.db'}'\n")
    monkeypatch.setenv("BODY_TRACKER_CONFIG", str(config))

    with TestClient(app_from_config()) as client:
        assert client.get("/api/sessions").json() == {"sessions": [], "total": 0}
        assert client.get("/").status_code == 200
        # no scheduler in standalone mode, but the request body must be accepted
        assert client.post("/api/sessions/trigger", json={}).status_code == 503
