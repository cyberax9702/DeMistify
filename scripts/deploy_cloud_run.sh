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
  DATA_STORE_LEGAL_ES
  SITE_PASSWORD
)

for var in "${required_vars[@]}"; do
  if [[ -z "${!var:-}" ]]; then
    echo "ERROR: Required variable ${var} is missing in .env" >&2
    exit 1
  fi
done

if (( ${#SITE_PASSWORD} < 16 )); then
  echo "WARNING: SITE_PASSWORD has fewer than 16 characters. A longer one is much harder to guess." >&2
fi

SYNTHESIS_BACKEND="${SYNTHESIS_BACKEND:-discoveryengine}"
RATE_LIMIT_PER_MINUTE="${RATE_LIMIT_PER_MINUTE:-15}"

FEEDBACK_BUCKET="${FEEDBACK_BUCKET:-${GCP_PROJECT_ID}-demistify-feedback}"
SERVICE_ACCOUNT="${SERVICE_NAME}-run@${GCP_PROJECT_ID}.iam.gserviceaccount.com"
SECRET="${SERVICE_NAME}-site-password"
g() { gcloud "$@" --project="${GCP_PROJECT_ID}"; }

# The service gets its own account: search, plus read/write on the feedback bucket only
g iam service-accounts describe "${SERVICE_ACCOUNT}" >/dev/null 2>&1 ||
  g iam service-accounts create "${SERVICE_NAME}-run"
g storage buckets describe "gs://${FEEDBACK_BUCKET}" >/dev/null 2>&1 || {
  g storage buckets create "gs://${FEEDBACK_BUCKET}" --location="${REGION}" \
    --uniform-bucket-level-access --public-access-prevention
  g storage buckets update "gs://${FEEDBACK_BUCKET}" --versioning
}
g projects add-iam-policy-binding "${GCP_PROJECT_ID}" \
  --member="serviceAccount:${SERVICE_ACCOUNT}" --role=roles/discoveryengine.viewer \
  --condition=None >/dev/null
g storage buckets add-iam-policy-binding "gs://${FEEDBACK_BUCKET}" \
  --member="serviceAccount:${SERVICE_ACCOUNT}" --role=roles/storage.objectUser >/dev/null

# The password travels on stdin, never on a command line
if g secrets describe "${SECRET}" >/dev/null 2>&1; then
  printf '%s' "${SITE_PASSWORD}" | g secrets versions add "${SECRET}" --data-file=-
else
  printf '%s' "${SITE_PASSWORD}" | g secrets create "${SECRET}" --data-file=-
fi
g secrets add-iam-policy-binding "${SECRET}" \
  --member="serviceAccount:${SERVICE_ACCOUNT}" --role=roles/secretmanager.secretAccessor >/dev/null

echo "Deploying ${SERVICE_NAME} to Cloud Run in project ${GCP_PROJECT_ID} (${REGION})..."
echo "Backend mode: ${SYNTHESIS_BACKEND} | Scale: 0..3 instances | Memory: 512Mi"

gcloud run deploy "${SERVICE_NAME}" \
  --project="${GCP_PROJECT_ID}" \
  --region="${REGION}" \
  --source="${ROOT_DIR}" \
  --allow-unauthenticated \
  --service-account="${SERVICE_ACCOUNT}" \
  --set-secrets="SITE_PASSWORD=${SECRET}:latest" \
  --min-instances=0 \
  --max-instances=3 \
  --memory=512Mi \
  --cpu=1 \
  --concurrency=40 \
  --timeout=60 \
  --set-env-vars="GCP_PROJECT_ID=${GCP_PROJECT_ID},GCP_LOCATION=${GCP_LOCATION:-global},GCS_BUCKET_NAME=${GCS_BUCKET_NAME},DISCOVERY_ENGINE_ID=${DISCOVERY_ENGINE_ID},SYNTHESIS_BACKEND=${SYNTHESIS_BACKEND},DATA_STORE_TAX_FED=${DATA_STORE_TAX_FED},DATA_STORE_TAX_CA=${DATA_STORE_TAX_CA},DATA_STORE_LEGAL=${DATA_STORE_LEGAL},RATE_LIMIT_PER_MINUTE=${RATE_LIMIT_PER_MINUTE},DATA_STORE_LEGAL_ES=${DATA_STORE_LEGAL_ES},FEEDBACK_BUCKET=${FEEDBACK_BUCKET},TAX_YEARS=${TAX_YEARS:-},LOG_USER_QUERIES=false"

echo ""
echo "Deployment complete."

echo "Running safety and dollar-figure checks..."
PYTHONPATH="${ROOT_DIR}/src" "${ROOT_DIR}/.venv/bin/python" "${ROOT_DIR}/scripts/check_live.py"
