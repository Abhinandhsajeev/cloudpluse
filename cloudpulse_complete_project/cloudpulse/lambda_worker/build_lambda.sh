#!/usr/bin/env bash
set -euo pipefail

# Packages the CloudPulse Lambda worker with pure-Python dependencies (works on macOS/Linux/WSL).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/.build"
ZIP_OUT="${SCRIPT_DIR}/cloudpulse_worker.zip"

rm -rf "${BUILD_DIR}" "${ZIP_OUT}"
mkdir -p "${BUILD_DIR}"

pip install --quiet --target "${BUILD_DIR}" -r "${SCRIPT_DIR}/requirements.txt"
cp "${SCRIPT_DIR}/handler.py" "${BUILD_DIR}/handler.py"

(cd "${BUILD_DIR}" && zip -qr "${ZIP_OUT}" .)
rm -rf "${BUILD_DIR}"

echo "Built Lambda package: ${ZIP_OUT} ($(du -h "${ZIP_OUT}" | cut -f1))"
