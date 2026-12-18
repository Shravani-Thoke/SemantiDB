
from datetime import timedelta

from fastapi.testclient import TestClient

from api.main import app
from api.routes import ingestion


def test_startup_removes_expired_sessions(tmp_path, monkeypatch):
    manager = ingestion.DatasetSessionManager(tmp_path)

    session = manager.create_session(
        "sales.csv",
        b"Product,Revenue\nLaptop,50000\n",
    )

    session_dir = tmp_path / session["dataset_id"]
    metadata_path = session_dir / "metadata.json"

    import json

    metadata = json.loads(
        metadata_path.read_text(encoding="utf-8")
    )

    expired_time = (
        manager._now() - timedelta(hours=25)
    ).isoformat()

    metadata["last_accessed_at"] = expired_time

    metadata_path.write_text(
        json.dumps(metadata),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        ingestion,
        "session_manager",
        manager,
    )

    with TestClient(app):
        pass

    assert not session_dir.exists()
