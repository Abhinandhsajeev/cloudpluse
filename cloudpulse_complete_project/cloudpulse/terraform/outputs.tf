output "dashboard_url" {
  description = "HTTPS URL for the CloudPulse web dashboard & FastAPI API."
  value       = "https://${aws_lb.main.dns_name}"
}

output "api_gateway_ingest_url" {
  description = "Serverless API Gateway HTTP API endpoint (POST /ingest -> Lambda -> SQS)."
  value       = "${aws_apigatewayv2_api.ingest.api_endpoint}/ingest"
}

output "ecr_repository_url" {
  description = "Amazon ECR repository URL for pushing Docker images."
  value       = aws_ecr_repository.app.repository_url
}

output "s3_reports_bucket" {
  description = "Encrypted S3 bucket storing processed JSON reports."
  value       = aws_s3_bucket.reports.bucket
}

output "sqs_queue_url" {
  description = "Main Amazon SQS job queue URL."
  value       = aws_sqs_queue.jobs.url
}

output "rds_endpoint" {
  description = "Private RDS PostgreSQL endpoint (accessible only inside VPC)."
  value       = aws_db_instance.postgres.address
}

output "asg_name" {
  description = "EC2 Auto Scaling Group name (used by CI/CD rolling refresh & load test proofs)."
  value       = aws_autoscaling_group.app.name
}

output "cloudwatch_dashboard_name" {
  description = "CloudWatch dashboard name in the AWS Console."
  value       = aws_cloudwatch_dashboard.main.dashboard_name
}

output "vpc_id" {
  description = "Custom VPC ID."
  value       = aws_vpc.main.id
}
