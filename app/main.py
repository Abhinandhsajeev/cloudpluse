"""CloudPulse — Scalable Cloud Job & Document Processing API + Dashboard.

Runs inside Docker on an EC2 Auto Scaling Group behind an HTTPS ALB.
In AWS mode: enqueues jobs into Amazon SQS -> processed by AWS Lambda -> S3 + RDS.
In Local mode: executes jobs asynchronously in-process using SQLite + local disk.
"""
from __future__ import annotations

import hashlib
import os
import socket
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from aws_clients import (
    enqueue_job,
    get_queue_depth,
    get_report,
    publish_metric,
    save_report_local,
)
from config import get_settings
from db import Job, get_db, get_session_factory, init_db
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from processor import analyze_payload
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

HOSTNAME = socket.gethostname()
APP_START = datetime.now(UTC)
INDEX_PATH = Path(__file__).parent / "templates" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="CloudPulse API",
    description="Scalable AWS cloud document & job processing platform (WiSe26 Cloud Computing Final Exam)",
    version="1.0.0",
    lifespan=lifespan,
)


class JobCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200, examples=["Quarterly Cloud Cost Review"])
    payload: str = Field(..., min_length=1, max_length=20000, examples=["Our scalable AWS architecture is fast, reliable, and secure."])
    job_type: str = Field(default="document_analysis", max_length=50)
    work_ms: int = Field(default=0, ge=0, le=5000, description="Optional synthetic processing delay for scaling demos")


class BulkJobCreate(BaseModel):
    count: int = Field(default=25, ge=1, le=200)
    title_prefix: str = Field(default="LoadTest Job", max_length=100)
    work_ms: int = Field(default=250, ge=0, le=3000)


class StressRequest(BaseModel):
    duration_seconds: int = Field(default=5, ge=1, le=30)
    intensity: int = Field(default=1, ge=1, le=4, description="Number of worker threads burning CPU")


def _serialize_job(job: Job) -> dict:
    return {
        "id": job.id,
        "title": job.title,
        "job_type": job.job_type,
        "status": job.status,
        "s3_key": job.s3_key,
        "summary": job.summary,
        "sentiment": job.sentiment,
        "word_count": job.word_count,
        "checksum": job.checksum,
        "processing_ms": job.processing_ms,
        "processed_by": job.processed_by,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }


def _process_job_locally(job_id: str, title: str, payload: str, work_ms: int) -> None:
    """In-process fallback worker used only when LOCAL_MODE=true."""
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if not job:
            return
        job.status = "PROCESSING"
        db.commit()

        report = analyze_payload(job_id, title, payload, work_ms=work_ms)
        s3_key = f"reports/{job_id}.json"
        save_report_local(s3_key, report)

        job.status = "COMPLETED"
        job.s3_key = s3_key
        job.summary = report["summary"]
        job.sentiment = report["sentiment"]
        job.word_count = report["word_count"]
        job.checksum = report["sha256_checksum"]
        job.processing_ms = report["processing_ms"]
        job.processed_by = f"local-worker@{HOSTNAME}"
        job.completed_at = datetime.now(UTC)
        db.commit()
    except Exception:  # noqa: BLE001 - any processing error marks the job FAILED
        db.rollback()
        job = db.get(Job, job_id)
        if job:
            job.status = "FAILED"
            db.commit()
    finally:
        db.close()


@app.get("/", response_class=HTMLResponse)
def dashboard():
    if not INDEX_PATH.exists():
        return HTMLResponse("<h1>CloudPulse API is running</h1>")
    return HTMLResponse(INDEX_PATH.read_text(encoding="utf-8"))


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    settings = get_settings()
    db_ok = True
    try:
        db.execute(select(1))
    except Exception:  # noqa: BLE001 - any DB error means unhealthy
        db_ok = False

    if not db_ok:
        raise HTTPException(status_code=503, detail="Database unreachable")

    return {
        "status": "healthy",
        "service": settings.app_name,
        "environment": settings.environment,
        "mode": "local" if settings.local_mode else "aws",
        "instance_host": HOSTNAME,
        "uptime_seconds": round((datetime.now(UTC) - APP_START).total_seconds(), 1),
        "database": "ok",
    }


@app.get("/api/metrics")
def metrics(db: Session = Depends(get_db)):
    settings = get_settings()
    rows = db.execute(select(Job.status, func.count(Job.id)).group_by(Job.status)).all()
    counts = {status: count for status, count in rows}
    total = sum(counts.values())

    avg_ms = db.execute(select(func.avg(Job.processing_ms)).where(Job.status == "COMPLETED")).scalar()
    sentiment_rows = db.execute(
        select(Job.sentiment, func.count(Job.id))
        .where(Job.sentiment.is_not(None))
        .group_by(Job.sentiment)
    ).all()

    return {
        "total_jobs": total,
        "queued": counts.get("QUEUED", 0),
        "processing": counts.get("PROCESSING", 0),
        "completed": counts.get("COMPLETED", 0),
        "failed": counts.get("FAILED", 0),
        "avg_processing_ms": round(float(avg_ms), 2) if avg_ms is not None else 0.0,
        "sentiments": {s: c for s, c in sentiment_rows},
        "queue": get_queue_depth(),
        "instance_host": HOSTNAME,
        "mode": "local" if settings.local_mode else "aws",
        "region": settings.aws_region,
    }


@app.get("/api/jobs")
def list_jobs(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Job).order_by(Job.created_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(Job.status == status.upper())
    jobs = db.execute(stmt).scalars().all()
    return {"items": [_serialize_job(j) for j in jobs], "instance_host": HOSTNAME}


@app.post("/api/jobs", status_code=202)
def create_job(
    body: JobCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    job_id = str(uuid.uuid4())
    job = Job(
        id=job_id,
        title=body.title,
        job_type=body.job_type,
        payload=body.payload,
        status="QUEUED",
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    msg = {
        "job_id": job_id,
        "title": body.title,
        "payload": body.payload,
        "job_type": body.job_type,
        "work_ms": body.work_ms,
    }

    if not settings.local_mode and settings.sqs_queue_url:
        msg_id = enqueue_job(msg)
        publish_metric("JobsSubmitted", 1.0)
        dispatch = f"sqs:{msg_id}"
    else:
        background_tasks.add_task(_process_job_locally, job_id, body.title, body.payload, body.work_ms)
        dispatch = "local-background"

    return {"job": _serialize_job(job), "dispatch": dispatch, "instance_host": HOSTNAME}


@app.post("/api/jobs/bulk", status_code=202)
def create_bulk_jobs(
    body: BulkJobCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Submit a burst of synthetic jobs to demonstrate SQS + Lambda scaling."""
    settings = get_settings()
    sample_texts = [
        "CloudPulse autoscaling stayed fast, reliable, and resilient under heavy traffic surge.",
        "Detected elevated latency and timeout warning on legacy server before migration to RDS.",
        "Quarterly infrastructure deployment completed with clean Terraform plans and zero outage.",
        "Security audit verified encryption at rest, HTTPS enforcement, and private DB subnets.",
    ]

    created_ids = []
    for i in range(body.count):
        job_id = str(uuid.uuid4())
        title = f"{body.title_prefix} #{i + 1}"
        payload = sample_texts[i % len(sample_texts)] + f" Batch sequence {i + 1}."
        job = Job(
            id=job_id,
            title=title,
            job_type="bulk_benchmark",
            payload=payload,
            status="QUEUED",
        )
        db.add(job)
        created_ids.append((job_id, title, payload))

    db.commit()

    if not settings.local_mode and settings.sqs_queue_url:
        for job_id, title, payload in created_ids:
            enqueue_job({
                "job_id": job_id,
                "title": title,
                "payload": payload,
                "job_type": "bulk_benchmark",
                "work_ms": body.work_ms,
            })
        publish_metric("JobsSubmitted", float(len(created_ids)))
        dispatch = "aws-sqs"
    else:
        for job_id, title, payload in created_ids:
            background_tasks.add_task(_process_job_locally, job_id, title, payload, body.work_ms)
        dispatch = "local-background"

    return {
        "submitted": len(created_ids),
        "dispatch": dispatch,
        "sample_ids": [j[0] for j in created_ids[:5]],
        "instance_host": HOSTNAME,
    }


@app.get("/api/jobs/{job_id}")
def get_job_detail(job_id: str, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    report = get_report(job.s3_key) if job.s3_key else None
    return {"job": _serialize_job(job), "report": report, "instance_host": HOSTNAME}


@app.post("/api/stress")
def cpu_stress(body: StressRequest):
    """Controlled CPU burn endpoint for live EC2 Auto Scaling Group demos.

    Guardrail: only enabled when ALLOW_STRESS_ENDPOINT=true (defaults to true in dev/demo).
    """
    if os.getenv("ALLOW_STRESS_ENDPOINT", "true").lower() not in ("1", "true", "yes"):
        raise HTTPException(status_code=403, detail="Stress endpoint disabled")

    end_time = time.time() + body.duration_seconds

    def _burn():
        data = b"cloudpulse-autoscaling-load"
        while time.time() < end_time:
            data = hashlib.sha256(data).digest()

    threads = [threading.Thread(target=_burn) for _ in range(body.intensity)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    return {
        "status": "completed",
        "duration_seconds": body.duration_seconds,
        "intensity": body.intensity,
        "instance_host": HOSTNAME,
    }
