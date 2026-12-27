"""AWS Lambda worker for CloudPulse.

Supports two event sources:
1. Amazon SQS (batch processing with partial batch failure reporting)
   -> Analyzes payload, writes encrypted JSON report to S3, updates RDS PostgreSQL,
      and publishes custom CloudWatch metrics.
2. Amazon API Gateway HTTP API (POST /ingest)
   -> Enqueues incoming job payloads directly to SQS (serverless ingestion path).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

S3_BUCKET = os.getenv("S3_BUCKET_NAME", "")
SQS_QUEUE_URL = os.getenv("SQS_QUEUE_URL", "")
DB_SECRET_ARN = os.getenv("DB_SECRET_ARN", "")
CW_NAMESPACE = os.getenv("CLOUDWATCH_NAMESPACE", "CloudPulse")
ENVIRONMENT = os.getenv("ENVIRONMENT", "dev")
AWS_REGION = os.getenv("AWS_REGION", "eu-central-1")

_cached_db_secret: dict[str, Any] | None = None

POSITIVE_WORDS = {
    "good", "great", "excellent", "fast", "reliable", "secure", "scalable",
    "happy", "success", "stable", "efficient", "clean", "best", "improved",
    "growth", "win", "awesome", "love", "positive", "resilient", "healthy",
}
NEGATIVE_WORDS = {
    "bad", "slow", "error", "fail", "failed", "down", "broken", "risk",
    "critical", "crash", "outage", "bug", "latency", "issue", "problem",
    "warning", "poor", "negative", "overload", "timeout", "breach",
}
STOP_WORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "can", "will", "into", "our", "your",
    "you", "all", "its", "they", "them", "been", "more", "than", "then",
}


def analyze_payload(job_id: str, title: str, payload: str, work_ms: int = 0) -> dict[str, Any]:
    start = time.perf_counter()
    if work_ms > 0:
        time.sleep(min(work_ms, 5000) / 1000.0)

    tokens = re.findall(r"[A-Za-z0-9]+", payload.lower())
    word_count = len(tokens)
    pos_hits = sum(1 for t in tokens if t in POSITIVE_WORDS)
    neg_hits = sum(1 for t in tokens if t in NEGATIVE_WORDS)
    score = pos_hits - neg_hits
    sentiment = "POSITIVE" if score > 0 else ("NEGATIVE" if score < 0 else "NEUTRAL")
    keywords = [w for w, _ in Counter(t for t in tokens if len(t) > 3 and t not in STOP_WORDS).most_common(5)]
    checksum = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)

    return {
        "job_id": job_id,
        "title": title,
        "word_count": word_count,
        "char_count": len(payload),
        "unique_words": len(set(tokens)),
        "sentiment": sentiment,
        "sentiment_score": score,
        "positive_hits": pos_hits,
        "negative_hits": neg_hits,
        "top_keywords": keywords,
        "sha256_checksum": checksum,
        "summary": f"{word_count} words, sentiment={sentiment} (+{pos_hits}/-{neg_hits}), keywords: {', '.join(keywords) or 'none'}",
        "processing_ms": elapsed_ms,
        "analyzed_at": datetime.now(UTC).isoformat(),
        "worker": "aws-lambda",
    }


def _get_db_secret() -> dict[str, Any]:
    global _cached_db_secret
    if _cached_db_secret is None:
        sm = boto3.client("secretsmanager", region_name=AWS_REGION)
        resp = sm.get_secret_value(SecretId=DB_SECRET_ARN)
        _cached_db_secret = json.loads(resp["SecretString"])
    return _cached_db_secret


def _update_rds(job_id: str, title: str, payload: str, job_type: str, s3_key: str, report: dict[str, Any]) -> None:
    if not DB_SECRET_ARN:
        return
    import pg8000.dbapi  # pure-Python PostgreSQL driver

    secret = _get_db_secret()
    conn = pg8000.dbapi.connect(
        user=secret["username"],
        password=secret["password"],
        host=secret["host"],
        port=int(secret.get("port", 5432)),
        database=secret.get("dbname", "cloudpulse"),
        ssl_context=True,
        timeout=10,
    )
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO jobs (id, title, job_type, payload, status, s3_key, summary,
                              sentiment, word_count, checksum, processing_ms,
                              processed_by, created_at, completed_at)
            VALUES (%s, %s, %s, %s, 'COMPLETED', %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                status = 'COMPLETED',
                s3_key = EXCLUDED.s3_key,
                summary = EXCLUDED.summary,
                sentiment = EXCLUDED.sentiment,
                word_count = EXCLUDED.word_count,
                checksum = EXCLUDED.checksum,
                processing_ms = EXCLUDED.processing_ms,
                processed_by = EXCLUDED.processed_by,
                completed_at = EXCLUDED.completed_at
            """,
            (
                job_id,
                title,
                job_type,
                payload,
                s3_key,
                report["summary"],
                report["sentiment"],
                report["word_count"],
                report["sha256_checksum"],
                report["processing_ms"],
                f"lambda:{os.getenv('AWS_LAMBDA_FUNCTION_NAME', 'cloudpulse-worker')}",
                datetime.now(UTC),
                datetime.now(UTC),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _emit_metric(name: str, value: float, unit: str = "Count") -> None:
    try:
        cw = boto3.client("cloudwatch", region_name=AWS_REGION)
        cw.put_metric_data(
            Namespace=CW_NAMESPACE,
            MetricData=[
                {
                    "MetricName": name,
                    "Value": value,
                    "Unit": unit,
                    "Dimensions": [{"Name": "Environment", "Value": ENVIRONMENT}],
                }
            ],
        )
    except Exception as exc:  # noqa: BLE001 - metrics must never break the worker
        logger.warning("Failed to publish metric %s: %s", name, exc)


def _handle_apigw_event(event: dict[str, Any]) -> dict[str, Any]:
    raw_body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        import base64

        raw_body = base64.b64decode(raw_body).decode("utf-8")

    try:
        body = json.loads(raw_body)
    except json.JSONDecodeError:
        return {"statusCode": 400, "body": json.dumps({"error": "Invalid JSON body"})}

    title = str(body.get("title", "API Gateway Job"))[:200]
    payload = str(body.get("payload", "")).strip()
    if not payload:
        return {"statusCode": 400, "body": json.dumps({"error": "Field 'payload' is required"})}

    job_id = str(uuid.uuid4())
    message = {
        "job_id": job_id,
        "title": title,
        "payload": payload,
        "job_type": str(body.get("job_type", "apigw_ingest"))[:50],
        "work_ms": int(body.get("work_ms", 0)),
    }

    sqs = boto3.client("sqs", region_name=AWS_REGION)
    sqs.send_message(QueueUrl=SQS_QUEUE_URL, MessageBody=json.dumps(message))
    _emit_metric("JobsSubmitted", 1.0)

    return {
        "statusCode": 202,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({"job_id": job_id, "status": "QUEUED", "via": "api-gateway-lambda"}),
    }


def _handle_sqs_event(event: dict[str, Any]) -> dict[str, Any]:
    s3 = boto3.client("s3", region_name=AWS_REGION)
    failures: list[dict[str, str]] = []
    succeeded = 0

    for record in event.get("Records", []):
        msg_id = record.get("messageId", "unknown")
        try:
            body = json.loads(record["body"])
            job_id = body["job_id"]
            title = body.get("title", "Untitled Job")
            payload = body["payload"]
            job_type = body.get("job_type", "document_analysis")
            work_ms = int(body.get("work_ms", 0))

            report = analyze_payload(job_id, title, payload, work_ms=work_ms)
            s3_key = f"reports/{job_id}.json"

            if S3_BUCKET:
                s3.put_object(
                    Bucket=S3_BUCKET,
                    Key=s3_key,
                    Body=json.dumps(report, indent=2).encode("utf-8"),
                    ContentType="application/json",
                    ServerSideEncryption="AES256",
                )

            _update_rds(job_id, title, payload, job_type, s3_key, report)
            _emit_metric("JobProcessingMs", report["processing_ms"], "Milliseconds")
            succeeded += 1
        except Exception:
            logger.exception("Error processing SQS message %s", msg_id)
            failures.append({"itemIdentifier": msg_id})

    if succeeded:
        _emit_metric("JobsProcessed", float(succeeded))

    # Partial batch failure response keeps good messages from being reprocessed
    return {"batchItemFailures": failures}


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if "Records" in event and event["Records"] and event["Records"][0].get("eventSource") == "aws:sqs":
        return _handle_sqs_event(event)
    if "requestContext" in event:
        return _handle_apigw_event(event)
    # Direct invocation fallback
    return {"statusCode": 200, "body": json.dumps(analyze_payload("direct", "Direct", event.get("payload", "")))}
