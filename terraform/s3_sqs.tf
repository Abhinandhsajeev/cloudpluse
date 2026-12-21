# Encrypted S3 Reports Bucket + Versioning + Lifecycle + SQS Queue with DLQ (Group A + Group B)

resource "random_id" "bucket_suffix" {
  byte_length = 4
}

resource "aws_s3_bucket" "reports" {
  bucket        = "${var.project_name}-${var.environment}-reports-${random_id.bucket_suffix.hex}"
  force_destroy = true # allows clean terraform destroy after demo
}

resource "aws_s3_bucket_public_access_block" "reports" {
  bucket                  = aws_s3_bucket.reports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "reports" {
  bucket = aws_s3_bucket.reports.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "reports" {
  bucket = aws_s3_bucket.reports.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.cloudpulse.arn
    }
  }
}

# Lifecycle rule: transition old reports to Infrequent Access & expire noncurrent versions
resource "aws_s3_bucket_lifecycle_configuration" "reports" {
  bucket = aws_s3_bucket.reports.id

  rule {
    id     = "reports-cost-optimization"
    status = "Enabled"

    filter {
      prefix = "reports/"
    }

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
}

# Dead-Letter Queue captures poison-pill jobs after 3 failed retries
resource "aws_sqs_queue" "dlq" {
  name                      = "${var.project_name}-${var.environment}-jobs-dlq"
  message_retention_seconds = 1209600 # 14 days
  kms_master_key_id         = aws_kms_key.cloudpulse.id
}

# Main SQS Queue feeding Lambda workers
resource "aws_sqs_queue" "jobs" {
  name                       = "${var.project_name}-${var.environment}-jobs-queue"
  visibility_timeout_seconds = 90
  message_retention_seconds  = 345600 # 4 days
  receive_wait_time_seconds  = 10     # long polling reduces API calls & cost
  kms_master_key_id          = aws_kms_key.cloudpulse.id

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}
