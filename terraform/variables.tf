variable "project_name" {
  description = "Short project prefix used for naming AWS resources."
  type        = string
  default     = "cloudpulse"
}

variable "environment" {
  description = "Deployment environment label (e.g., demo, staging, prod)."
  type        = string
  default     = "demo"
}

variable "aws_region" {
  description = "AWS region (eu-central-1 Frankfurt is closest to Berlin)."
  type        = string
  default     = "eu-central-1"
}

variable "vpc_cidr" {
  description = "CIDR block for the custom VPC."
  type        = string
  default     = "10.0.0.0/16"
}

variable "enable_nat_gateway" {
  description = "Provision a NAT Gateway in Public Subnet A for private subnet egress (Group B). Set false only if minimizing hourly cost while testing locally."
  type        = bool
  default     = true
}

variable "instance_type" {
  description = "EC2 instance type for the Auto Scaling Group."
  type        = string
  default     = "t3.micro"
}

variable "asg_min_size" {
  description = "Minimum EC2 instances in Auto Scaling Group."
  type        = number
  default     = 2
}

variable "asg_desired_capacity" {
  description = "Desired EC2 instances at startup."
  type        = number
  default     = 2
}

variable "asg_max_size" {
  description = "Maximum EC2 instances during traffic spikes."
  type        = number
  default     = 4
}

variable "db_instance_class" {
  description = "RDS PostgreSQL instance class."
  type        = string
  default     = "db.t4g.micro"
}

variable "db_multi_az" {
  description = "Enable Multi-AZ standby replica for RDS (doubles DB cost; set true for HA production demos)."
  type        = bool
  default     = false
}

variable "db_backup_retention_days" {
  description = "Automated RDS backup retention window (days)."
  type        = number
  default     = 7
}

variable "acm_certificate_arn" {
  description = "Optional existing ACM certificate ARN for a custom domain. Leave empty to auto-generate a self-signed certificate imported into ACM for zero-cost HTTPS."
  type        = string
  default     = ""
}

variable "container_image_tag" {
  description = "Docker image tag in ECR deployed to the EC2 Auto Scaling Group."
  type        = string
  default     = "latest"
}

variable "lambda_zip_path" {
  description = "Path to the built Lambda deployment package (run lambda_worker/build_lambda.sh first). If missing, Terraform falls back to zipping handler.py alone."
  type        = string
  default     = "../lambda_worker/cloudpulse_worker.zip"
}

variable "alarm_email" {
  description = "Optional email address to receive CloudWatch SNS alarm notifications."
  type        = string
  default     = ""
}
