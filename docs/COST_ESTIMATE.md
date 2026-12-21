# CloudPulse — AWS Cost Estimate (`eu-central-1`, Frankfurt)

> **Pricing Basis:** Public AWS Frankfurt (`eu-central-1`) on-demand list prices (checked Q4 2026, USD, excl. VAT). Students on **AWS Free Tier** or promotional credits may pay less for EC2 `t3.micro`, RDS `db.t4g.micro`, S3, SQS, Lambda, and CloudWatch.

---

## Scenario A: 24/7 Always-On Monthly Estimate (Production-Like Baseline)

Assumes `730 hours/month`, default `terraform.tfvars` (`2 × t3.micro`, `1 × db.t4g.micro` Single-AZ, `1 × NAT Gateway`, `1 × ALB`, light traffic ≤1 LCU, ≤100K jobs/month).

| AWS Service | Configuration | Unit Rate (`eu-central-1`) | Est. Monthly Cost (USD) |
|---|---|---|---|
| **NAT Gateway** (zonal) | 1 GW + 1 EIP (Group B) | $0.052/hr + $0.005/hr EIP + $0.052/GB | **~$41.61** |
| **Application Load Balancer** | 1 ALB + ~1 LCU light traffic | $0.027/hr + $0.008/LCU-hr | **~$25.55** *(~$19.71 idle)* |
| **EC2 Auto Scaling Group** | 2 × `t3.micro` (16 GB gp3 EBS ea.) | $0.012/hr × 2 + EBS (~$0.095/GB-mo) | **~$20.56** *(burst to 4 = +$0.024/hr)* |
| **RDS PostgreSQL 16** | `db.t4g.micro` Single-AZ + 20 GB gp3 | ~$0.018–$0.019/hr + ~$2.60 gp3 | **~$16.00** *(Multi-AZ ≈ 2×)* |
| **AWS KMS** | 1 Customer-Managed Key | $1.00/key-mo + API calls | **~$1.05** |
| **Secrets Manager** | 1 DB credential secret | $0.40/secret-mo | **~$0.40** |
| **S3 + ECR + SQS + Lambda + API GW + CloudWatch** | Exam-scale traffic & <1 GB storage | Free Tier / low usage | **~$0.50 – $2.00** |
| **Public IPv4 addresses** | ALB nodes (~2 IPs) | $0.005/hr each | **~$7.30** |
| **Estimated Monthly Total** | **Always-On (24/7)** | | **~$113 – $115 / month** |

> **Biggest Cost Drivers (Great Talking Point for the Professor!):**
> **NAT Gateway (~36%)** + **ALB + Public IPv4s (~29%)** make up **~65% of the monthly bill** — NOT the compute or database!

---

## Scenario B: Actual Student Exam Budget (Deploy → Test → Destroy)

Because the entire stack is codified in **Terraform**, the team only runs AWS during **development, load testing, and the 15-minute live demo**, tearing it down immediately after with `./scripts/destroy.sh`.

| Active AWS Window | Hours | Estimated Total Cost (excl. Free Tier) |
|---|---|---|
| Quick smoke test + screenshots | 4 hrs | **~$0.65** |
| Full team rehearsal + load tests + exam day | 12 hrs | **~$1.90** |
| Left running for 3 full days before exam | 72 hrs | **~$11.30** |

*Formula: ~$0.155/hr while running (`NAT $0.052 + ALB $0.027 + 2×t3.micro $0.024 + RDS ~$0.019 + IPv4s ~$0.015 + EBS/KMS/misc ~$0.018`).*

---

## Cost-Optimization Measures Built Into CloudPulse

1. **Free S3 VPC Gateway Endpoint (`vpc.tf`):** Keeps S3 report uploads off the NAT Gateway, avoiding $0.052/GB NAT data-processing fees.
2. **Single-AZ NAT Gateway Toggle (`enable_nat_gateway`):** Saves ~$42/mo vs Multi-AZ NAT (explicitly documented as an HA-vs-cost tradeoff!).
3. **SQS Long Polling (10s):** Cuts empty `ReceiveMessage` API charges drastically.
4. **S3 Lifecycle Rule (`s3_sqs.tf`):** Moves reports older than 30 days to `STANDARD_IA` and expires old noncurrent versions.
5. **CloudWatch Log Retention (14 days):** Prevents unbounded log storage costs.
6. **Zero-Cost HTTPS Option:** Auto-generated self-signed cert imported into ACM removes domain registration fees for the exam demo.
7. **Terraform Destroy (`scripts/destroy.sh`):** One command eliminates all idle hourly charges after presentation.

---

## Pricing References
- AWS EC2 On-Demand `eu-central-1` (`t3.micro` = $0.012/hr): `aws-pricing.com/eu-central-1.html`
- AWS NAT Gateway `eu-central-1` ($0.052/hr, $0.052/GB): `costfluent.com/blog/aws-data-transfer-egress-costs`
- AWS ALB `eu-central-1` ($0.027/hr, $0.008/LCU-hr): `clowdey.ai/blog/load-balancer-costs/`
- AWS RDS `db.t4g.micro` (~$12–$14/mo instance + gp3 storage): `bytebase.com/dbcost/rds-pricing/`
