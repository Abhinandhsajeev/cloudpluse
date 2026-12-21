# CloudPulse — 4-Person Team Split, Live Demo Runbook & Oral Defense Q&A

> **Remember the #1 Grading Rule from the Exam PDF:**  
> *"Even if you have a working system, if you don't know anything about it, then you get zero points."*  
> Every team member must be able to explain: **(1) What you built, (2) How it went, (3) Why you chose it, (4) What alternatives you didn't use.**

---

## 1. Fair 4-Person Ownership Split (Zero Overlap)

| Member | Role | Owned Files / AWS Services | Rubric Points Covered |
|---|---|---|---|
| **Member 1** | **Network, Security & Data Architect** | `terraform/vpc.tf`, `security.tf`, `rds.tf` • VPC, 3-tier subnets, IGW, NAT GW, S3 Endpoint, SGs, KMS CMK, ACM TLS, IAM, RDS PostgreSQL, Secrets Manager | Base (IaaS + RDS) + **Group B** |
| **Member 2** | **Container & Auto-Scaling Engineer** | `app/*` (FastAPI, HTML dashboard, Dockerfile) + `terraform/compute.tf` • ECR, ALB (HTTPS+redirect), Launch Template, IMDSv2, SSM, EC2 ASG + Target Tracking | Base (Scaling) + **Group C (Containers)** |
| **Member 3** | **Serverless & PaaS Pipeline Engineer** | `lambda_worker/*` + `terraform/s3_sqs.tf`, `lambda_apigw.tf`, `monitoring.tf` • S3, SQS + DLQ, API Gateway, Lambda (partial batch failure), CloudWatch Dashboard & Alarms + SNS | **Group A** + **Group C (Serverless)** |
| **Member 4** | **DevOps, IaC & Performance Engineer** | `terraform/versions.tf`, `variables.tf`, `outputs.tf` + `.github/workflows/ci-cd.yml` + `loadtest/*` + `scripts/*` + `tests/*` + `docs/COST_ESTIMATE.md` | **Group D** + **Group E** |

---

## 2. 15-Minute Technical-Meeting Demo Runbook

* **0:00 – 1:00 (Slide 1–2):** Project summary, problem solved, and rubric score map (Base + Groups A–E).
* **1:00 – 2:30 (Slide 3):** Walk through `docs/architecture_diagram.png` — highlight 3-tier VPC + dual scaling path.
* **2:30 – 3:30 (Slide 4–5):** Security/networking highlights + grounded AWS cost estimate (`~$0.155/hr` demo, `~$114/mo` 24/7).
* **3:30 – 5:30 (Slide 6–7):** CI/CD pipeline + Load-test proof charts (HTTP throughput/latency, ASG scale-out, SQS→Lambda drain).
* **5:30 – 7:00 (Slide 8–9):** Quick skim of 4-person contributions & key challenges/tradeoffs.
* **7:00 – 11:00 (Live Demo — 4 min!):**
  1. Open `https://<alb-dns>` → show **HTTPS padlock** (explain ACM self-signed cert) and live `instance_host` changing across requests (proves **ALB + Multi-AZ**!).
  2. Click **Burst 20 Jobs** (or run `curl -X POST <api-gw>/ingest`) → show status move `QUEUED → COMPLETED` and open the JSON report modal stored in **S3**.
  3. Open **AWS Console** tabs pre-loaded in browser:
     - **CloudWatch Dashboard** (`cloudpulse-demo-overview`) — show live graphs & DLQ alarm.
     - **S3 Bucket** — open one encrypted `reports/<id>.json` object (show KMS + Versioning).
     - **RDS & VPC** — show `Publicly accessible: No` and strict Security Groups.
     - **GitHub Actions** — show the green CI/CD run.
* **11:00 – 15:00:** Individual oral Q&A with the professor.

*(Pro tip: Pre-warm 2 browser tabs — dashboard + AWS CloudWatch — and run one load test 15 minutes before presenting so CloudWatch already shows fresh spikes!)*

---

## 3. Individual Oral Defense Q&A Cheat Sheet

### Member 1 — Network, Security & Data Architect
- **Why 3 subnet tiers instead of putting everything in 1 public subnet?** Defense in depth! Only the ALB and NAT Gateway are reachable from the internet. EC2/Lambda sit in private app subnets (no public IPs), and RDS sits in isolated DB subnets with *no* internet route — even a compromised web node can't expose the DB directly to the internet.
- **Why RDS PostgreSQL instead of PostgreSQL installed on EC2?** Managed PaaS handles automated patching, 7-day point-in-time backups, KMS encryption at rest, and optional 1-flag Multi-AZ failover. *Alternative rejected:* Self-managed DB on EC2 (cheaper by a few dollars, higher ops burden, lower resilience).
- **Why Secrets Manager instead of `.env` files or Terraform plaintext outputs?** Credentials are generated randomly, KMS-encrypted, never committed to Git, and retrieved at runtime via IAM roles. Enables future automatic key rotation.
- **Why Single-AZ NAT Gateway + S3 Gateway Endpoint?** S3 Gateway Endpoint is **free** and keeps S3 traffic inside AWS's private backbone (bypassing NAT data charges). Single-AZ NAT saves ~$42/mo vs Multi-AZ NAT — we explicitly note the availability tradeoff (AZ-a failure cuts private outbound internet, though S3 still works).
- **Why SSM Session Manager instead of SSH port 22?** Zero open inbound admin ports, zero `.pem` key sharing across 4 teammates, IAM-authenticated & audited access.

### Member 2 — Container & Auto-Scaling Engineer
- **Why Docker on EC2 ASG instead of ECS Fargate or running Python directly on EC2?** Docker guarantees identical runtime between local dev, CI tests, and AWS. Running on EC2 ASG directly showcases classic **IaaS scaling mechanics** (Launch Templates, Target Groups, health checks, IMDSv2, rolling Instance Refresh) while keeping costs low (`t3.micro`). *Alternatives considered:* Bare Python on EC2 (dependency drift, harder rollbacks); ECS Fargate (cleaner serverless containers, slightly higher cost per vCPU-hr & hides EC2 ASG internals).
- **How does your Auto Scaling Policy work?** Two **Target Tracking** policies: (1) `ASGAverageCPUUtilization = 50%`, (2) `ALBRequestCountPerTarget = 200`. CloudWatch automatically creates scale-out (fast) and scale-in (conservative cooldown) alarms.
- **Why multi-stage Dockerfile + non-root user?** Builder stage keeps `gcc`/`libpq-dev` out of the final image (smaller pull time = faster ASG scale-out & smaller attack surface). Running as `appuser` limits blast radius if the app is exploited.
- **Why IMDSv2 (`http_tokens = required`) with hop limit 2?** Prevents SSRF attacks from stealing EC2 IAM credentials via metadata endpoint; hop limit 2 lets the Docker container reach IMDSv2 securely.
- **Why health check on `/api/health` instead of `/`?** `/api/health` executes `SELECT 1` on PostgreSQL so the ALB stops routing traffic to instances that lost DB connectivity, rather than just returning a static HTML page.

### Member 3 — Serverless & PaaS Pipeline Engineer
- **Why SQS + Lambda instead of running analysis synchronously inside FastAPI?** Decoupling! Web requests return **HTTP 202 Accepted** in milliseconds even during a burst of 100 jobs. If workers slow down or crash, SQS buffers messages safely for 4 days without dropping requests.
- **What is the Dead-Letter Queue (DLQ) and why `maxReceiveCount = 3`?** If a malformed "poison-pill" message fails 3 times, SQS moves it to the DLQ and triggers our **CloudWatch Alarm → SNS**, preventing infinite retry loops while preserving the message for inspection.
- **Why `ReportBatchItemFailures` in Lambda?** With `batch_size = 5`, if message #4 fails, returning `batchItemFailures` tells SQS to retry *only* message #4 — messages #1–3 and #5 aren't wastefully reprocessed!
- **Why API Gateway HTTP API instead of REST API?** HTTP API is **~70% cheaper**, lower latency, and natively proxies JSON to Lambda — we didn't need REST API-only features like usage plans, request validators, or WAF caching rules.
- **Why `pg8000` (pure Python) in Lambda instead of `psycopg2-binary`?** Avoids OS/CPU architecture binary mismatches (`manylinux`/`arm64`) when teammates package Lambda on Windows/macOS/Linux.

### Member 4 — DevOps, IaC & Performance Engineer
- **Why Terraform instead of AWS CloudFormation?** Multi-cloud portability, cleaner HCL readability, native `tls`/`random`/`archive` providers, instant `terraform plan` diffs, and huge industry adoption. *Alternative:* CloudFormation (zero external binary, AWS-managed state, tighter AWS-only support).
- **How did you avoid hardcoded AWS keys in GitHub Actions?** **GitHub OIDC (`id-token: write`)** exchanges a short-lived signed JWT for temporary AWS STS credentials via `aws_deploy_role` — zero long-lived access keys to leak or rotate.
- **What happens when someone pushes a commit to `main`?** Stage 1 runs `ruff` + `pytest` (both API and Lambda tests). Stage 2 runs `terraform fmt` + `validate`. Stage 3 builds Docker, pushes immutable SHA-tagged image to ECR, packages Lambda zip, and triggers an **ASG Rolling Instance Refresh** (keeping `min 50%` healthy = zero downtime!).
- **What did your load test prove, and what's the difference between local & AWS results?** Local benchmark measured single-instance FastAPI ceiling (~585 RPS peak, p95 jumping from 5.8 ms → 113.5 ms at 20 users). On AWS, spreading across 2–4 EC2 instances behind ALB keeps p95 flat while SQS + Lambda absorbs bulk jobs asynchronously. *(Always state clearly which charts are measured vs illustrative target models!)*
- **Which AWS resource costs the most and how would you cut costs by 40%?** NAT Gateway (~$41.61/mo, ~36%). Using **VPC Interface/Gateway Endpoints** where possible, keeping dev environments on `enable_nat_gateway = false`, or destroying stacks nightly via CI schedule cuts costs dramatically.

---

## 4. General Cloud Computing Exam Topics to Review (PDF Page 6!)

The professor warned he will also ask general course concepts. Review these quickly:
- **IaaS vs PaaS vs SaaS** (and Shared Responsibility Model — *security OF the cloud vs IN the cloud*)
- **Horizontal scaling (scale-out)** vs **Vertical scaling (scale-up)** — why horizontal is preferred for elasticity & HA
- **High Availability (Multi-AZ)** vs **Disaster Recovery (Multi-Region)**; **RTO** vs **RPO**
- **Stateless vs Stateful** services (why FastAPI containers must be stateless so ASG can terminate any node!)
- **CAP theorem / Eventual consistency** & **Decoupling with queues (SQS)**
- **Encryption at rest (KMS/AES-256)** vs **Encryption in transit (TLS 1.3)**
- **CAPEX vs OPEX** & Pay-as-you-go cloud economics
- **IaC (declarative Terraform vs imperative shell scripts)**, immutability, & drift detection
- **CI vs CD vs Continuous Deployment** & **Blue/Green vs Rolling vs Canary** deployments
