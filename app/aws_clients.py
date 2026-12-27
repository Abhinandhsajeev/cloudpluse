"""AWS service clients (SQS, S3, CloudWatch) with clean local-mode fallbacks."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from config import get_settings

logger = logging.getLogger(__name__)


def enqueue_job(message: dict) -> str | None:
    settings = get_settings()
    if settings.local_mode or not settings.sqs_queue_url:
        return None
    import boto3

    sqs = boto3.client("sqs", region_name=settings.aws_region)
    resp = sqs.send_message(
        QueueUrl=settings.sqs_queue_url,
        MessageBody=json.dumps(message),
    )
    return resp.get("MessageId")


def get_queue_depth() -> dict:
    settings = get_settings()
    if settings.local_mode or not settings.sqs_queue_url:
        return {"visible": 0, "in_flight": 0, "mode": "local"}
    import boto3

    sqs = boto3.client("sqs", region_name=settings.aws_region)
    resp = sqs.get_queue_attributes(
        QueueUrl=settings.sqs_queue_url,
        AttributeNames=[
            "ApproximateNumberOfMessages",
            "ApproximateNumberOfMessagesNotVisible",
        ],
    )
    attrs = resp.get("Attributes", {})
    return {
        "visible": int(attrs.get("ApproximateNumberOfMessages", 0)),
        "in_flight": int(attrs.get("ApproximateNumberOfMessagesNotVisible", 0)),
        "mode": "aws-sqs",
    }


def save_report_local(s3_key: str, report: dict) -> str:
    settings = get_settings()
    target = Path(settings.local_reports_dir) / s3_key
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return str(target)


def get_report(s3_key: str) -> dict | None:
    settings = get_settings()
    if settings.local_mode or not settings.s3_bucket_name:
        target = Path(settings.local_reports_dir) / s3_key
        if target.exists():
            return json.loads(target.read_text(encoding="utf-8"))
        return None
    import boto3
    from botocore.exceptions import ClientError

    s3 = boto3.client("s3", region_name=settings.aws_region)
    try:
        obj = s3.get_object(Bucket=settings.s3_bucket_name, Key=s3_key)
        return json.loads(obj["Body"].read().decode("utf-8"))
    except ClientError:
        return None


def publish_metric(metric_name: str, value: float, unit: str = "Count") -> None:
    settings = get_settings()
    if settings.local_mode:
        return
    try:
        import boto3

        cw = boto3.client("cloudwatch", region_name=settings.aws_region)
        cw.put_metric_data(
            Namespace=settings.cloudwatch_namespace,
            MetricData=[
                {
                    "MetricName": metric_name,
                    "Value": value,
                    "Unit": unit,
                    "Dimensions": [
                        {"Name": "Environment", "Value": settings.environment},
                    ],
                }
            ],
        )
    except Exception as exc:  # noqa: BLE001 - metrics must never break requests
        logger.warning("Failed to publish metric %s: %s", metric_name, exc)
