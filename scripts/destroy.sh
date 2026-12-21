#!/usr/bin/env bash
set -euo pipefail

# Tears down ALL CloudPulse AWS resources cleanly so no hourly charges remain.
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "⚠️  This will DESTROY all CloudPulse AWS resources defined in terraform/."
read -r -p "Type 'destroy' to confirm: " confirm
if [[ "${confirm}" != "destroy" ]]; then
  echo "Aborted."
  exit 0
fi

cd "${ROOT_DIR}/terraform"
terraform destroy -auto-approve
echo "✅ All CloudPulse resources destroyed. Double-check AWS Billing / Cost Explorer in 24h."
