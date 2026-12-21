# Private Managed RDS PostgreSQL + Secrets Manager + Automated Backups (PaaS DB + Group B)

resource "random_password" "db_password" {
  length           = 24
  special          = true
  override_special = "!#%&*()-_=+[]"
}

resource "aws_db_subnet_group" "rds" {
  name       = "${var.project_name}-${var.environment}-db-subnets"
  subnet_ids = aws_subnet.private_db[*].id

  tags = {
    Name = "${var.project_name}-db-subnet-group"
  }
}

resource "aws_db_instance" "postgres" {
  identifier              = "${var.project_name}-${var.environment}-pg"
  engine                  = "postgres"
  engine_version          = "16"
  instance_class          = var.db_instance_class
  allocated_storage       = 20
  max_allocated_storage   = 50
  storage_type            = "gp3"
  storage_encrypted       = true
  kms_key_id              = aws_kms_key.cloudpulse.arn

  db_name                 = "cloudpulse"
  username                = "cp_admin"
  password                = random_password.db_password.result
  port                    = 5432

  db_subnet_group_name    = aws_db_subnet_group.rds.name
  vpc_security_group_ids  = [aws_security_group.rds.id]
  publicly_accessible     = false
  multi_az                = var.db_multi_az

  # Explicit automated backup scheduling & protection (Group B)
  backup_retention_period = var.db_backup_retention_days
  backup_window           = "02:00-03:00"
  maintenance_window      = "sun:03:30-sun:04:30"
  copy_tags_to_snapshot   = true

  # Demo teardown friendly (set skip_final_snapshot=false and deletion_protection=true in prod!)
  skip_final_snapshot     = true
  deletion_protection     = false

  enabled_cloudwatch_logs_exports = ["postgresql"]

  tags = {
    Name = "${var.project_name}-${var.environment}-rds"
  }
}

resource "aws_secretsmanager_secret" "rds" {
  name                    = "${var.project_name}/${var.environment}/rds-credentials"
  description             = "Database connection credentials for CloudPulse RDS PostgreSQL"
  kms_key_id              = aws_kms_key.cloudpulse.arn
  recovery_window_in_days = 0 # allows clean re-creation during student testing
}

resource "aws_secretsmanager_secret_version" "rds" {
  secret_id = aws_secretsmanager_secret.rds.id
  secret_string = jsonencode({
    username = aws_db_instance.postgres.username
    password = random_password.db_password.result
    host     = aws_db_instance.postgres.address
    port     = aws_db_instance.postgres.port
    dbname   = aws_db_instance.postgres.db_name
  })
}
