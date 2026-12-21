#!/usr/bin/env bash
# Deploy DeMistify to Google Cloud Run (scale-to-zero, cost-capped free public service).
# Usage:
#   ./scripts/deploy_cloud_run.sh [service-name] [region]
# Requires: gcloud CLI authenticated and a local .env file with your GCP IDs.

set -euo pipefail

SERVICE_NAME="${1:-demistify}"
REGION="${2:-us-central1}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${ROOT_DIR}/.env"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "ERROR: ${ENV_FILE} not found. Copy .env.example to .env and fill in your GCP IDs first." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

required_vars=(
  GCP_PROJECT_ID
  GCS_BUCKET_NAME
  DISCOVERY_ENGINE_ID
  DATA_STORE_TAX_FED
  DATA_STORE_TAX_CA
  DATA_STORE_LEGAL
)

for var in "${required_vars[@]}"; do
  if [[ -z "${!var:-}" ]]; then
    echo "ERROR: Required variable ${var} is missing in .env" >&2
    exit 1
  fi
done

SYNTHESIS_BACKEND="${SYNTHESIS_BACKEND:-discoveryengine}"
RATE_LIMIT_PER_MINUTE="${RATE_LIMIT_PER_MINUTE:-15}"

echo "Deploying ${SERVICE_NAME} to Cloud Run in project ${GCP_PROJECT_ID} (${REGION})..."
echo "Backend mode: ${SYNTHESIS_BACKEND} | Scale: 0..3 instances | Memory: 512Mi"

gcloud run deploy "${SERVICE_NAME}" \
  --project="${GCP_PROJECT_ID}" \
  --region="${REGION}" \
  --source="${ROOT_DIR}" \
  --allow-unauthenticated \
  --min-instances=0 \
  --max-instances=3 \
  --memory=512Mi \
  --cpu=1 \
  --concurrency=40 \
  --timeout=60 \
  --set-env-vars="GCP_PROJECT_ID=${GCP_PROJECT_ID},GCP_LOCATION=${GCP_LOCATION:-global},GCS_BUCKET_NAME=${GCS_BUCKET_NAME},DISCOVERY_ENGINE_ID=${DISCOVERY_ENGINE_ID},SYNTHESIS_BACKEND=${SYNTHESIS_BACKEND},DATA_STORE_TAX_FED=${DATA_STORE_TAX_FED},DATA_STORE_TAX_CA=${DATA_STORE_TAX_CA},DATA_STORE_LEGAL=${DATA_STORE_LEGAL},RATE_LIMIT_PER_MINUTE=${RATE_LIMIT_PER_MINUTE},LOG_USER_QUERIES=false"

echo ""
echo "Deployment complete! Recommended production safety checks:"
echo "  1. Set a monthly GCP Billing Budget alert on project ${GCP_PROJECT_ID}."
echo "  2. Grant the Cloud Run runtime service account only roles/discoveryengine.viewer."
echo "  3. Add Cloud Armor or Cloudflare Turnstile before sharing widely on social media."
