"""Runtime configuration for CloudPulse API.

Supports both AWS production mode (Secrets Manager + RDS PostgreSQL + SQS + S3)
and zero-config local mode (SQLite + in-process mock worker) for rapid dev & testing.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache


def _fetch_db_secret(secret_arn: str, region: str) -> dict:
    """Load RDS credentials from AWS Secrets Manager at startup."""
    import boto3

    client = boto3.client("secretsmanager", region_name=region)
    resp = client.get_secret_value(SecretId=secret_arn)
    return json.loads(resp["SecretString"])


class Settings:
    def __init__(self) -> None:
        self.app_name: str = os.getenv("APP_NAME", "CloudPulse")
        self.environment: str = os.getenv("ENVIRONMENT", "dev")
        self.aws_region: str = os.getenv("AWS_REGION", "eu-central-1")
        self.local_mode: bool = os.getenv("LOCAL_MODE", "true").lower() in ("1", "true", "yes")

        self.db_secret_arn: str = os.getenv("DB_SECRET_ARN", "")
        self.sqs_queue_url: str = os.getenv("SQS_QUEUE_URL", "")
        self.s3_bucket_name: str = os.getenv("S3_BUCKET_NAME", "")
        self.cloudwatch_namespace: str = os.getenv("CLOUDWATCH_NAMESPACE", "CloudPulse")
        self.local_reports_dir: str = os.getenv("LOCAL_REPORTS_DIR", "/tmp/cloudpulse_reports")

        self.database_url: str = self._resolve_database_url()

    def _resolve_database_url(self) -> str:
        explicit = os.getenv("DATABASE_URL")
        if explicit:
            return explicit
        if not self.local_mode and self.db_secret_arn:
            secret = _fetch_db_secret(self.db_secret_arn, self.aws_region)
            user = secret["username"]
            password = secret["password"]
            host = secret["host"]
            port = secret.get("port", 5432)
            dbname = secret.get("dbname", "cloudpulse")
            return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{dbname}?sslmode=require"
        return "sqlite:///./cloudpulse_local.db"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
