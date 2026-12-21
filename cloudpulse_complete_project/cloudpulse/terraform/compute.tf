# Amazon ECR + HTTPS Application Load Balancer + EC2 Auto Scaling Group (Base Scaling + Group C)

resource "aws_ecr_repository" "app" {
  name                 = "${var.project_name}-${var.environment}"
  image_tag_mutability = "MUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.cloudpulse.arn
  }
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/cloudpulse/${var.environment}/app"
  retention_in_days = 14
}

# Application Load Balancer in Public Subnets across 2 AZs
resource "aws_lb" "main" {
  name               = "${var.project_name}-${var.environment}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = aws_subnet.public[*].id

  enable_deletion_protection = false

  tags = {
    Name = "${var.project_name}-alb"
  }
}

resource "aws_lb_target_group" "app" {
  name     = "${var.project_name}-${var.environment}-tg"
  port     = 8000
  protocol = "HTTP"
  vpc_id   = aws_vpc.main.id

  health_check {
    path                = "/api/health"
    protocol            = "HTTP"
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  deregistration_delay = 30
}

# HTTP listener redirects 100% of plaintext traffic to HTTPS (Group B security)
resource "aws_lb_listener" "http_redirect" {
  load_balancer_arn = aws_lb.main.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type = "redirect"
    redirect {
      port        = "443"
      protocol    = "HTTPS"
      status_code = "HTTP_301"
    }
  }
}

# HTTPS TLS listener forwarding to private EC2 Auto Scaling Group
resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = local.certificate_arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}

# EC2 Launch Template bootstrapping Docker + pulling FastAPI image from ECR
locals {
  user_data = <<-EOF
    #!/bin/bash
    set -euxo pipefail

    dnf update -y
    dnf install -y docker aws-cli
    systemctl enable --now docker

    # Authenticate to private ECR repository using instance IAM role (zero stored keys)
    aws ecr get-login-password --region ${var.aws_region} | \
      docker login --username AWS --password-stdin ${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.aws_region}.amazonaws.com

    IMAGE_URI="${aws_ecr_repository.app.repository_url}:${var.container_image_tag}"

    # Retry pull briefly in case CI/CD push races initial terraform apply
    for i in $(seq 1 10); do
      if docker pull "$IMAGE_URI"; then
        break
      fi
      sleep 15
    done

    docker rm -f cloudpulse || true
    docker run -d \
      --name cloudpulse \
      --restart unless-stopped \
      -p 8000:8000 \
      -e LOCAL_MODE="false" \
      -e ENVIRONMENT="${var.environment}" \
      -e AWS_REGION="${var.aws_region}" \
      -e DB_SECRET_ARN="${aws_secretsmanager_secret.rds.arn}" \
      -e SQS_QUEUE_URL="${aws_sqs_queue.jobs.url}" \
      -e S3_BUCKET_NAME="${aws_s3_bucket.reports.bucket}" \
      -e CLOUDWATCH_NAMESPACE="CloudPulse" \
      --log-driver=awslogs \
      --log-opt awslogs-region="${var.aws_region}" \
      --log-opt awslogs-group="${aws_cloudwatch_log_group.app.name}" \
      "$IMAGE_URI"
  EOF
}

resource "aws_launch_template" "app" {
  name_prefix   = "${var.project_name}-${var.environment}-lt-"
  image_id      = data.aws_ami.al2023.id
  instance_type = var.instance_type

  iam_instance_profile {
    name = aws_iam_instance_profile.ec2_app.name
  }

  vpc_security_group_ids = [aws_security_group.app.id]

  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_size           = 16
      volume_type           = "gp3"
      encrypted             = true
      kms_key_id            = aws_kms_key.cloudpulse.arn
      delete_on_termination = true
    }
  }

  metadata_options {
    http_tokens                 = "required" # Enforce IMDSv2 (security best practice)
    http_put_response_hop_limit = 2          # Required for Docker containers calling instance metadata
  }

  user_data = base64encode(local.user_data)

  tag_specifications {
    resource_type = "instance"
    tags = {
      Name = "${var.project_name}-${var.environment}-app"
    }
  }
}

resource "aws_autoscaling_group" "app" {
  name                      = "${var.project_name}-${var.environment}-asg"
  min_size                  = var.asg_min_size
  desired_capacity          = var.asg_desired_capacity
  max_size                  = var.asg_max_size
  vpc_zone_identifier       = aws_subnet.private_app[*].id
  target_group_arns         = [aws_lb_target_group.app.arn]
  health_check_type         = "ELB"
  health_check_grace_period = 180

  launch_template {
    id      = aws_launch_template.app.id
    version = "$Latest"
  }

  instance_refresh {
    strategy = "Rolling"
    preferences {
      min_healthy_percentage = 50
    }
  }

  tag {
    key                 = "Name"
    value               = "${var.project_name}-${var.environment}-asg-node"
    propagate_at_launch = true
  }

  depends_on = [aws_db_instance.postgres, aws_secretsmanager_secret_version.rds]
}

# Target Tracking Scaling Policy #1: Average CPU Utilization 50%
resource "aws_autoscaling_policy" "cpu_target" {
  name                   = "${var.project_name}-cpu-target-tracking"
  autoscaling_group_name = aws_autoscaling_group.app.name
  policy_type            = "TargetTrackingScaling"

  target_tracking_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ASGAverageCPUUtilization"
    }
    target_value = 50.0
  }
}

# Target Tracking Scaling Policy #2: ALB Request Count per Target
resource "aws_autoscaling_policy" "alb_requests" {
  name                   = "${var.project_name}-alb-req-tracking"
  autoscaling_group_name = aws_autoscaling_group.app.name
  policy_type            = "TargetTrackingScaling"

  target_tracking_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ALBRequestCountPerTarget"
      resource_label         = "${aws_lb.main.arn_suffix}/${aws_lb_target_group.app.arn_suffix}"
    }
    target_value = 200.0
  }
}
