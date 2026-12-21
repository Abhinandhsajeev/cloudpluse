"""Automated tests for CloudPulse FastAPI service (run in GitHub Actions CI)."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# Configure isolated local mode BEFORE importing app modules
TMP_DIR = tempfile.mkdtemp(prefix="cloudpulse_test_")
os.environ["LOCAL_MODE"] = "true"
os.environ["DATABASE_URL"] = f"sqlite:///{TMP_DIR}/test.db"
os.environ["LOCAL_REPORTS_DIR"] = f"{TMP_DIR}/reports"

APP_DIR = str(Path(__file__).resolve().parent.parent / "app")
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402


def test_health_endpoint():
    with TestClient(app) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "healthy"
        assert body["database"] == "ok"


def test_submit_and_retrieve_job():
    with TestClient(app) as client:
        create_resp = client.post(
            "/api/jobs",
            json={
                "title": "CI Test Report",
                "payload": "Our scalable AWS platform is fast, reliable, and secure.",
                "work_ms": 0,
            },
        )
        assert create_resp.status_code == 202
        job_id = create_resp.json()["job"]["id"]

        detail = client.get(f"/api/jobs/{job_id}")
        assert detail.status_code == 200
        data = detail.json()
        assert data["job"]["status"] == "COMPLETED"
        assert data["job"]["sentiment"] == "POSITIVE"
        assert data["report"]["sha256_checksum"]
        assert data["report"]["word_count"] == 9


def test_bulk_jobs_and_metrics():
    with TestClient(app) as client:
        bulk_resp = client.post("/api/jobs/bulk", json={"count": 5, "work_ms": 0})
        assert bulk_resp.status_code == 202
        assert bulk_resp.json()["submitted"] == 5

        metrics_resp = client.get("/api/metrics")
        assert metrics_resp.status_code == 200
        m = metrics_resp.json()
        assert m["total_jobs"] >= 5
        assert m["completed"] >= 5
