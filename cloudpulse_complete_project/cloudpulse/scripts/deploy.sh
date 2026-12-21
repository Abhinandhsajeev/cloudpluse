#!/usr/bin/env bash
set -euo pipefail

# Guided end-to-end deployment script for CloudPulse on AWS (eu-central-1).
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REGION="${AWS_REGION:-eu-central-1}"

echo "==> Step 1/5: Packaging Lambda worker with pg8000..."
bash "${ROOT_DIR}/lambda_worker/build_lambda.sh"

echo "==> Step 2/5: Initializing Terraform..."
cd "${ROOT_DIR}/terraform"
if [[ ! -f terraform.tfvars ]]; then
  cp terraform.tfvars.example terraform.tfvars
  echo "Created terraform/terraform.tfvars from example — edit if desired."
fi
terraform init

echo "==> Step 3/5: Provisioning ECR repository first so we can push the app image..."
terraform apply -auto-approve -target=aws_kms_key.cloudpulse -target=aws_ecr_repository.app
ECR_URL="$(terraform output -raw ecr_repository_url 2>/dev/null || true)"

if [[ -z "${ECR_URL}" ]]; then
  ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
  ECR_URL="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com/cloudpulse-demo"
fi

echo "==> Step 4/5: Building & pushing Docker image to ${ECR_URL}:latest..."
aws ecr get-login-password --region "${REGION}" | docker login --username AWS --password-stdin "${ECR_URL%/*}"
docker build --platform linux/amd64 -t "${ECR_URL}:latest" "${ROOT_DIR}/app"
docker push "${ECR_URL}:latest"

echo "==> Step 5/5: Applying full CloudPulse infrastructure..."
terraform apply -auto-approve

echo ""
echo "✅ CloudPulse deployed! Key endpoints:"
terraform output
echo ""
echo "Note: Self-signed TLS cert triggers a browser warning (click Advanced -> Proceed)."
echo "IMPORTANT: Run './scripts/destroy.sh' right after your exam demo to stop AWS billing!"
