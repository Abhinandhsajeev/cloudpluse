# Serverless Job Worker (Lambda + SQS Event Source Mapping) & API Gateway HTTP API (Group A + Group C)

data "archive_file" "lambda_fallback" {
  type        = "zip"
  source_file = "${path.module}/../lambda_worker/handler.py"
  output_path = "${path.module}/../lambda_worker/.fallback_worker.zip"
}

locals {
  use_prebuilt_zip = fileexists("${path.module}/${var.lambda_zip_path}")
  lambda_zip       = local.use_prebuilt_zip ? "${path.module}/${var.lambda_zip_path}" : data.archive_file.lambda_fallback.output_path
  lambda_hash      = local.use_prebuilt_zip ? filebase64sha256("${path.module}/${var.lambda_zip_path}") : data.archive_file.lambda_fallback.output_base64sha256
}

resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${var.project_name}-${var.environment}-worker"
  retention_in_days = 14
}

resource "aws_lambda_function" "worker" {
  function_name    = "${var.project_name}-${var.environment}-worker"
  role             = aws_iam_role.lambda_worker.arn
  handler          = "handler.handler"
  runtime          = "python3.12"
  timeout          = 60
  memory_size      = 256
  filename         = local.lambda_zip
  source_code_hash = local.lambda_hash

  vpc_config {
    subnet_ids         = aws_subnet.private_app[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }

  environment {
    variables = {
      S3_BUCKET_NAME       = aws_s3_bucket.reports.bucket
      SQS_QUEUE_URL        = aws_sqs_queue.jobs.url
      DB_SECRET_ARN        = aws_secretsmanager_secret.rds.arn
      CLOUDWATCH_NAMESPACE = "CloudPulse"
      ENVIRONMENT          = var.environment
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda]
}

# SQS -> Lambda Event Source Mapping (automatically scales concurrent Lambdas with queue depth!)
resource "aws_lambda_event_source_mapping" "sqs_trigger" {
  event_source_arn                   = aws_sqs_queue.jobs.arn
  function_name                      = aws_lambda_function.worker.arn
  batch_size                         = 5
  maximum_batching_window_in_seconds = 2
  function_response_types            = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = 20
  }
}

# Serverless API Gateway HTTP API (POST /ingest -> Lambda -> SQS)
resource "aws_apigatewayv2_api" "ingest" {
  name          = "${var.project_name}-${var.environment}-ingest-api"
  protocol_type = "HTTP"

  cors_configuration {
    allow_origins = ["*"]
    allow_methods = ["POST", "OPTIONS"]
    allow_headers = ["content-type"]
  }
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.ingest.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.worker.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "ingest_post" {
  api_id    = aws_apigatewayv2_api.ingest.id
  route_key = "POST /ingest"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.ingest.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_burst_limit = 100
    throttling_rate_limit  = 50
  }
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.worker.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.ingest.execution_arn}/*/*"
}
