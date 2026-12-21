"""Unit tests for CloudPulse AWS Lambda worker."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

WORKER_DIR = str(Path(__file__).resolve().parent.parent / "lambda_worker")
if WORKER_DIR not in sys.path:
    sys.path.insert(0, WORKER_DIR)

import handler  # noqa: E402


def test_analyze_payload_positive():
    report = handler.analyze_payload(
        "job-1",
        "Architecture Review",
        "Fast, reliable, and scalable AWS cloud system with clean security.",
    )
    assert report["sentiment"] == "POSITIVE"
    assert report["word_count"] == 10
    assert len(report["sha256_checksum"]) == 64


def test_analyze_payload_negative():
    report = handler.analyze_payload(
        "job-2",
        "Incident",
        "Critical outage caused slow latency and timeout error.",
    )
    assert report["sentiment"] == "NEGATIVE"
    assert report["negative_hits"] >= 3


def test_sqs_partial_batch_failure_reporting():
    event = {
        "Records": [
            {
                "eventSource": "aws:sqs",
                "messageId": "good-1",
                "body": json.dumps({"job_id": "j1", "title": "OK", "payload": "stable cloud"}),
            },
            {
                "eventSource": "aws:sqs",
                "messageId": "bad-1",
                "body": "{not valid json",
            },
        ]
    }
    with patch("handler.boto3.client"):
        resp = handler.handler(event, None)
    assert resp == {"batchItemFailures": [{"itemIdentifier": "bad-1"}]}
