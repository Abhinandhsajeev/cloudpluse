# CloudPulse — Scalable AWS Document & Job Processing Platform

**Course:** Cloud Computing — Winter Semester 2026 (University of Europe for Applied Sciences)  
**Exam Option:** Technical Option #2 (Custom Cloud Project)  
**Team Size:** 4 Members  
**Target Rubric Tier:** **95–100 / 100** (Base Dual Scaling + **All 5 Feature Groups A–E** + CI/CD)  
**Region:** `eu-central-1` (Frankfurt, Germany)

---

## What CloudPulse Does

CloudPulse accepts text/document jobs through **two paths**:
1. **Web Dashboard & REST API (Containerized):** Users or load testers hit an **HTTPS Application Load Balancer** fronting an **EC2 Auto Scaling Group** running Dockerized **FastAPI** containers (`min 2`, `max 4`).
2. **Serverless Ingestion API:** External clients `POST /ingest` directly to **Amazon API Gateway (HTTP API)** → **AWS Lambda** → **Amazon SQS**.

Both paths push jobs into an **encrypted Amazon SQS Queue** (with a **Dead-Letter Queue** after 3 retries). An **AWS Lambda worker** drains the queue concurrently, runs deterministic text/sentiment/keyword/SHA-256 analysis, writes the structured JSON report to **KMS-encrypted Amazon S3** (versioned + lifecycle rule), updates metadata in **private RDS PostgreSQL**, and emits custom **CloudWatch** metrics.

---

## Rubric Coverage Matrix

| Rubric Tier / Group | CloudPulse Implementation |
|---|---|
| **Base (≤55): IaaS** | Custom VPC (`10.0.0.0/16`), 2 AZs, 3-tier subnets, EC2 `t3.micro` running Docker |
| **Base (≤65): PaaS DB + Subnets** | Managed **RDS PostgreSQL 16** (`db.t4g.micro`) isolated in private DB subnets |
| **Base (≤75): Dynamic Scaling** | **Dual scaling:** EC2 ASG (CPU 50% + ALB req/target) **+** SQS-driven Lambda concurrency |
| **Group A (2+ non-RDS PaaS)** | **S3**, **SQS + DLQ**, **API Gateway HTTP API**, **Secrets Manager**, **ECR**, **CloudWatch + SNS** |
| **Group B (Security)** | **HTTPS/TLS 1.3** (ACM) + HTTP→HTTPS redirect, **CMK KMS encryption at rest** everywhere, **7-day automated RDS backups**, **S3 versioning**, **NAT Gateway** + **S3 Gateway Endpoint**, **IMDSv2**, **SSM Session Manager** (no public SSH port 22!), least-privilege **IAM Roles** |
| **Group C (Containers & Serverless)** | Multi-stage **Docker** container in **ECR** + **AWS Lambda** (Python 3.12, partial batch failure reporting) |
| **Group D (Load Testing + Proof)** | `loadtest/load_test.py` + `loadtest/generate_charts.py` + 6-widget CloudWatch dashboard |
| **Group E (IaC + CI/CD)** | Modular **Terraform** (`terraform/`) + **GitHub Actions** (`.github/workflows/ci-cd.yml`: Ruff, pytest, Terraform validate, Docker→ECR, OIDC login, ASG rolling refresh) |

---

## Repository Structure

```text
cloudpulse/
├── app/                          # Dockerized FastAPI web dashboard & REST API
├── lambda_worker/                # Serverless SQS/APIGW Lambda worker + build_lambda.sh
├── tests/                        # Automated pytest suite (API + Lambda)
├── terraform/                    # Full AWS Infrastructure as Code (7 modular .tf files)
├── .github/workflows/ci-cd.yml   # GitHub Actions CI/CD pipeline
├── loadtest/                     # Async HTTP/SQS load harness + chart generator + charts/
├── scripts/                      # Guided deploy.sh and safe destroy.sh
├── docs/                         # Architecture PNG, Cost Estimate, 4-Person Team & Q&A Guide
└── CloudPulse_Presentation.pptx  # Ready-to-present 10-slide exam deck
```

---

## 1. Quick Start — Local Preview & Tests (Zero AWS Cost)

```bash
# Run automated unit tests
pytest -v

# Option A: Run directly with SQLite local fallback
cd app
pip install -r requirements.txt
LOCAL_MODE=true uvicorn main:app --host 0.0.0.0 --port 8000 --reload

# Option B: Run full Docker + PostgreSQL 16 locally
cd app
docker compose up --build
```

Open `http://localhost:8000`, submit a job, click **Burst 20 Jobs**, and inspect the JSON report modal!

---

## 2. Deploy to AWS (`eu-central-1`)

### Prerequisites
- Personal AWS account + AWS CLI configured (`aws configure`)
- **Terraform >= 1.6**, **Docker Desktop**, **Python 3.12+**, `zip`

### One-Command Guided Deploy
```bash
chmod +x scripts/*.sh lambda_worker/build_lambda.sh
./scripts/deploy.sh
```

What `deploy.sh` does:
1. Packages `lambda_worker/handler.py` + pure-Python `pg8000` into `cloudpulse_worker.zip`.
2. Creates `terraform/terraform.tfvars` from the example (if missing) and runs `terraform init`.
3. Provisions **KMS** + **Amazon ECR** first so the Docker image has a destination.
4. Builds `linux/amd64` Docker image and pushes it to **ECR**.
5. Runs `terraform apply` for the full VPC, NAT, RDS, S3, SQS, Lambda, API Gateway, ALB, ASG, and CloudWatch stack.

> **Important Note on HTTPS Certificate:** By default (`acm_certificate_arn = ""`), Terraform generates a self-signed certificate and imports it into **ACM** so HTTPS works immediately with zero domain cost. Your browser will display a certificate warning on first visit — click *Advanced → Proceed*. Mentioning ACM DNS-validated cert + Route 53 for production makes a great **tradeoff** slide talking point!

---

## 3. Run Automated Load Tests (Group D Proof)

```bash
# Replace with `terraform output -raw dashboard_url`
python3 loadtest/load_test.py \
  --url https://<YOUR-ALB-DNS> \
  --insecure \
  --levels 5,15,30,50 \
  --phase-seconds 20 \
  --burst-jobs 100 \
  --stress \
  --output loadtest/results_aws.json

python3 loadtest/generate_charts.py \
  --results loadtest/results_aws.json \
  --outdir loadtest/charts \
  --label "Measured Live AWS ALB Benchmark (eu-central-1)"
```

Then open **AWS CloudWatch → Dashboards → `cloudpulse-demo-overview`** and take screenshots of ASG CPU, Running Instances, SQS Queue Depth, and Lambda Concurrency to paste alongside the charts in `CloudPulse_Presentation.pptx`!

---

## 4. Tear Down Immediately After Testing / Exam

```bash
./scripts/destroy.sh
```
This removes the NAT Gateway, ALB, EC2 instances, RDS, and S3 bucket so **ongoing hourly billing drops to $0**. Double-check AWS Billing / Cost Explorer 24 hours later.

---

## 5. GitHub Actions CI/CD Setup (Member 4)
1. Push this folder to a GitHub repository.
2. Create an IAM OIDC Provider for `token.actions.githubusercontent.com` and an IAM Role (`AWS_DEPLOY_ROLE_ARN`) with ECR push + ASG `StartInstanceRefresh` permissions.
3. Add repository secret `AWS_DEPLOY_ROLE_ARN` in **Settings → Secrets and variables → Actions**.
4. Uncomment the S3 remote backend block in `terraform/versions.tf` once you create your state bucket + DynamoDB lock table.
5. Push to `main` — GitHub Actions runs **Ruff → pytest → Terraform validate → Docker build & push → ASG rolling refresh**!
