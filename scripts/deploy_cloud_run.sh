#!/usr/bin/env bash
# Deploy DeMistify to Google Cloud Run (scale-to-zero, cost-capped free public service).
# Usage:
#   ./scripts/deploy_cloud_run.sh [service-name] [region]
# Requires: gcloud CLI authenticated and a local .env file with your GCP IDs.
#
# Visitors keep the version they have until the new one passes scripts/check_live.py. If a check
# fails, nothing changes for them.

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
)
SITE_PUBLIC="${SITE_PUBLIC:-false}"
if [[ "${SITE_PUBLIC}" != "true" ]]; then
  required_vars+=(SITE_PASSWORD)
fi

for var in "${required_vars[@]}"; do
  if [[ -z "${!var:-}" ]]; then
    echo "ERROR: Required variable ${var} is missing in .env" >&2
    exit 1
  fi
done

if [[ "${SITE_PUBLIC}" == "true" ]]; then
  SITE_PASSWORD=""
  echo "SITE_PUBLIC=true: the site will be open to everyone, with no password and no tester tabs."
  echo "Set a budget alert first: https://console.cloud.google.com/billing/budgets"
elif (( ${#SITE_PASSWORD} < 16 )); then
  echo "WARNING: SITE_PASSWORD has fewer than 16 characters. A longer one is much harder to guess." >&2
fi

SYNTHESIS_BACKEND="${SYNTHESIS_BACKEND:-discoveryengine}"
RATE_LIMIT_PER_MINUTE="${RATE_LIMIT_PER_MINUTE:-15}"
DAILY_SEARCHES_PER_VISITOR="${DAILY_SEARCHES_PER_VISITOR:-60}"
DAILY_SEARCH_LIMIT="${DAILY_SEARCH_LIMIT:-1000}"
PYTHON="${ROOT_DIR}/.venv/bin/python"

FEEDBACK_BUCKET="${FEEDBACK_BUCKET:-${GCP_PROJECT_ID}-demistify-feedback}"
SERVICE_ACCOUNT="${SERVICE_NAME}-run@${GCP_PROJECT_ID}.iam.gserviceaccount.com"
SECRET="${SERVICE_NAME}-site-password"
g() { gcloud "$@" --project="${GCP_PROJECT_ID}"; }

# A first deploy has no earlier version to keep showing, so Google does not allow --no-traffic, and
# the new version is live before it is checked. A list that can't be read stops the script here:
# taking that for a first deploy would skip the check.
existing="$(g run services list --region="${REGION}" --filter="metadata.name=${SERVICE_NAME}" --format='value(metadata.name)')"
traffic_flag=()
if [[ -n "${existing}" ]]; then
  traffic_flag=(--no-traffic)
elif [[ "${SITE_PUBLIC}" == "true" ]]; then
  echo "ERROR: ${SERVICE_NAME} has never been deployed, so everyone would see it before it is checked." >&2
  echo "Deploy it once with SITE_PASSWORD, then deploy again with SITE_PUBLIC=true." >&2
  exit 1
fi

# The service gets its own account: search, plus read/write on the feedback bucket only
g iam service-accounts describe "${SERVICE_ACCOUNT}" >/dev/null 2>&1 ||
  g iam service-accounts create "${SERVICE_NAME}-run"
g storage buckets describe "gs://${FEEDBACK_BUCKET}" >/dev/null 2>&1 || {
  g storage buckets create "gs://${FEEDBACK_BUCKET}" --location="${REGION}" \
    --uniform-bucket-level-access --public-access-prevention
  g storage buckets update "gs://${FEEDBACK_BUCKET}" --versioning
}
# Removing a post must remove it for good, and Google otherwise keeps deleted files for 7 days
g storage buckets update "gs://${FEEDBACK_BUCKET}" --clear-soft-delete
g projects add-iam-policy-binding "${GCP_PROJECT_ID}" \
  --member="serviceAccount:${SERVICE_ACCOUNT}" --role=roles/discoveryengine.viewer \
  --condition=None >/dev/null
g storage buckets add-iam-policy-binding "gs://${FEEDBACK_BUCKET}" \
  --member="serviceAccount:${SERVICE_ACCOUNT}" --role=roles/storage.objectUser >/dev/null

# The password travels on stdin, never on a command line. The new version gets this exact copy of
# it, so a changed password never reaches the version visitors are using.
if [[ "${SITE_PUBLIC}" == "true" ]]; then
  password_flag=(--clear-secrets)
else
  if g secrets describe "${SECRET}" >/dev/null 2>&1; then
    added="$(printf '%s' "${SITE_PASSWORD}" | g secrets versions add "${SECRET}" --data-file=- --format='value(name)')"
    SECRET_VERSION="${added##*/}"
  else
    printf '%s' "${SITE_PASSWORD}" | g secrets create "${SECRET}" --data-file=-
    SECRET_VERSION=1
  fi
  if [[ ! "${SECRET_VERSION}" =~ ^[0-9]+$ ]]; then
    echo "ERROR: Google did not say which version of the password it saved. Nothing was deployed." >&2
    exit 1
  fi
  g secrets add-iam-policy-binding "${SECRET}" \
    --member="serviceAccount:${SERVICE_ACCOUNT}" --role=roles/secretmanager.secretAccessor >/dev/null
  password_flag=(--set-secrets="SITE_PASSWORD=${SECRET}:${SECRET_VERSION}")
fi


echo "Deploying ${SERVICE_NAME} to Cloud Run in project ${GCP_PROJECT_ID} (${REGION})..."
echo "Backend mode: ${SYNTHESIS_BACKEND} | Scale: 0..3 instances | Memory: 512Mi"

gcloud run deploy "${SERVICE_NAME}" \
  --project="${GCP_PROJECT_ID}" \
  --region="${REGION}" \
  --source="${ROOT_DIR}" \
  --allow-unauthenticated \
  --service-account="${SERVICE_ACCOUNT}" \
  "${password_flag[@]}" \
  ${traffic_flag[@]+"${traffic_flag[@]}"} \
  --tag=candidate \
  --min-instances=0 \
  --max-instances=3 \
  --memory=512Mi \
  --cpu=1 \
  --concurrency=40 \
  --timeout=60 \
  --set-env-vars="GCP_PROJECT_ID=${GCP_PROJECT_ID},GCP_LOCATION=${GCP_LOCATION:-global},GCS_BUCKET_NAME=${GCS_BUCKET_NAME},DISCOVERY_ENGINE_ID=${DISCOVERY_ENGINE_ID},SYNTHESIS_BACKEND=${SYNTHESIS_BACKEND},DATA_STORE_TAX_FED=${DATA_STORE_TAX_FED},DATA_STORE_TAX_CA=${DATA_STORE_TAX_CA},DATA_STORE_LEGAL=${DATA_STORE_LEGAL},RATE_LIMIT_PER_MINUTE=${RATE_LIMIT_PER_MINUTE},DATA_STORE_LEGAL_ES=${DATA_STORE_LEGAL_ES},FEEDBACK_BUCKET=${FEEDBACK_BUCKET},TAX_YEARS=${TAX_YEARS:-},DAILY_SEARCHES_PER_VISITOR=${DAILY_SEARCHES_PER_VISITOR},DAILY_SEARCH_LIMIT=${DAILY_SEARCH_LIMIT},SITE_PUBLIC=${SITE_PUBLIC},SHOW_TESTER_TABS=${SHOW_TESTER_TABS:-false},FAQ_CACHE_TTL_SECONDS=${FAQ_CACHE_TTL_SECONDS:-3600},GEMINI_MODEL=${GEMINI_MODEL:-gemini-3-flash-preview},LOG_USER_QUERIES=false"

CANDIDATE_URL="$(g run services describe "${SERVICE_NAME}" --region="${REGION}" --format=json | "${PYTHON}" -c '
import json, sys
traffic = json.load(sys.stdin)["status"].get("traffic") or []
print(next((t["url"] for t in traffic if t.get("tag") == "candidate" and t.get("url")), ""))')"
if [[ -z "${CANDIDATE_URL}" ]]; then
  if (( ${#traffic_flag[@]} )); then
    echo "ERROR: Google gave no address for the new version, so it was not checked. Visitors still see the old one." >&2
  else
    echo "ERROR: Google gave no address for the new version, so it was not checked. This was the first deploy, so it is already live." >&2
  fi
  exit 1
fi

echo ""
echo "Checking the new version before visitors see it: ${CANDIDATE_URL}"
if ! PYTHONPATH="${ROOT_DIR}/src" SITE_PASSWORD="${SITE_PASSWORD}" "${PYTHON}" "${ROOT_DIR}/scripts/check_live.py" "${CANDIDATE_URL}"; then
  if (( ${#traffic_flag[@]} )); then
    echo "ERROR: A check failed. Visitors still see the old version, and the new one stays at the address above." >&2
  else
    echo "ERROR: A check failed. This was the first deploy, so the new version is already live." >&2
  fi
  exit 1
fi

g run services update-traffic "${SERVICE_NAME}" --region="${REGION}" --to-latest
echo "All checks passed. The new version is live."
