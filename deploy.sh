#!/bin/bash
# Copyright 2025 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

set -e

# Variable Configuration
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
PROJECT_ID=$1
REGION="us-central1"
DISPLAY_NAME="IAM Agent Service"
SERVICE_ACCOUNT=$2
BIGQUERY_DATASET=agent_logs
BIGQUERY_TABLE=application_history
STAGING_BUCKET="gs://${PROJECT_ID}-adk-staging"

# =============================================================================
# Enable Required APIs
# =============================================================================
echo "🔌 Enabling required APIs..."
gcloud services enable \
  aiplatform.googleapis.com \
  modelarmor.googleapis.com \
  cloudtrace.googleapis.com \
  run.googleapis.com \
  cloudfunctions.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  bigquery.googleapis.com \
  storage.googleapis.com \
  iam.googleapis.com \
  cloudresourcemanager.googleapis.com \
  iap.googleapis.com \
  telemetry.googleapis.com \
  --project="${PROJECT_ID}"

echo "✅ APIs enabled successfully!"

# =============================================================================
# Setup Model Armor
# =============================================================================
echo "Starting Model Armor setup..."
TEMPLATE_NAME="iam-security-template"

# Check if template exists
if ! gcloud model-armor templates describe "${TEMPLATE_NAME}" --project="${PROJECT_ID}" --location="${REGION}" > /dev/null 2>&1; then
    echo "🛡️ Creating Model Armor template: ${TEMPLATE_NAME}..."
    gcloud model-armor templates create "${TEMPLATE_NAME}" \
        --project="${PROJECT_ID}" \
        --location="${REGION}" \
        --rai-settings-filters='[{ "filterType": "HATE_SPEECH", "confidenceLevel": "MEDIUM_AND_ABOVE" },{ "filterType": "HARASSMENT", "confidenceLevel": "MEDIUM_AND_ABOVE" },{ "filterType": "SEXUALLY_EXPLICIT", "confidenceLevel": "MEDIUM_AND_ABOVE" }]' \
        --basic-config-filter-enforcement=enabled \
        --malicious-uri-filter-settings-enforcement=enabled
else
    echo "✅ Model Armor template already exists: ${TEMPLATE_NAME}"
fi

# =============================================================================
# Deploy Slack Webhook (Cloud Functions Gen2)
# =============================================================================
echo "Starting deployment of Slack Webhook..."

cd "${SCRIPT_DIR}/webhook"

echo "📤 Deploying Slack Webhook function..."
gcloud functions deploy slack-webhook \
--gen2 \
--region="${REGION}" \
--runtime=python312 \
--memory=256MB \
--timeout=300s \
--min-instances=0 \
--max-instances=10 \
--project="${PROJECT_ID}" \
--service-account="${SERVICE_ACCOUNT}" \
--run-service-account="${SERVICE_ACCOUNT}" \
--source=. \
--entry-point=webhook_to_slack \
--trigger-http \
--no-allow-unauthenticated

echo "✅ Slack Webhook deployment completed successfully!"

# =============================================================================
# Setup BigQuery
# =============================================================================
echo "Starting BigQuery setup..."

# Create Dataset
if ! bq show --project_id="${PROJECT_ID}" "${BIGQUERY_DATASET}" > /dev/null 2>&1; then
    echo "📊 Creating BigQuery Dataset: ${BIGQUERY_DATASET}..."
    bq --location=us-central1 mk --dataset --description "IAM Agent Staging Dataset" "${PROJECT_ID}:${BIGQUERY_DATASET}"
else
    echo "✅ BigQuery Dataset already exists: ${BIGQUERY_DATASET}"
fi

# Create Table using SQL file
echo "📊 Creating BigQuery Table: ${BIGQUERY_TABLE}..."
# Replace dataset and table names in SQL with environment variables
sed -e "s/BQ_DATASET/${BIGQUERY_DATASET}/g" \
    -e "s/BQ_TABLE/${BIGQUERY_TABLE}/g" \
    "${SCRIPT_DIR}/scripts/setup_bigquery.sql" | \
bq query --use_legacy_sql=false --project_id="${PROJECT_ID}"

echo "✅ BigQuery setup completed!"

# =============================================================================
# Deploy IAM Agent Service
# =============================================================================

# Move to iam-agent-service directory
cd "${SCRIPT_DIR}/backend"

# Get Slack Webhook URL
echo "Retrieving Slack Webhook Cloud Function URL..."
SLACK_WEBHOOK_URL=$(gcloud functions describe slack-webhook --gen2 --region="${REGION}" --project="${PROJECT_ID}" --format='value(serviceConfig.uri)' 2>/dev/null || echo "")
if [ -z "${SLACK_WEBHOOK_URL}" ]; then
    echo "⚠️  slack-webhook Cloud Function not found. Please verify it is deployed."
    exit 1
fi

# Deploy to Vertex AI Agent Engine
echo "Starting deployment to Vertex AI Agent Engine..."
echo "Project ID: ${PROJECT_ID}"
echo "Region: ${REGION}"
echo "Display Name: ${DISPLAY_NAME}"
echo "Service Account: ${SERVICE_ACCOUNT}"
echo "BigQuery Dataset: ${BIGQUERY_DATASET}"
echo "BigQuery Table: ${BIGQUERY_TABLE}"
echo "Staging Bucket: ${STAGING_BUCKET}"
echo "Slack Webhook URL: ${SLACK_WEBHOOK_URL}"

# Check if staging bucket exists, create if not
if ! gcloud storage buckets describe "${STAGING_BUCKET}" > /dev/null 2>&1; then
    echo "🪣 Creating staging bucket: ${STAGING_BUCKET}..."
    gcloud storage buckets create "${STAGING_BUCKET}" --project="${PROJECT_ID}" --location="${REGION}" --uniform-bucket-level-access
else
    echo "✅ Staging bucket already exists: ${STAGING_BUCKET}"
fi

# Execute deployment (run inside virtual environment using uv run)
uv run python deploy.py "${PROJECT_ID}" "${REGION}" "${DISPLAY_NAME}" "${SERVICE_ACCOUNT}" "${BIGQUERY_DATASET}" "${BIGQUERY_TABLE}" "${STAGING_BUCKET}" "${SLACK_WEBHOOK_URL}"

echo "✅ ${DISPLAY_NAME} deployed to Vertex AI Agent Engine successfully!"

# =============================================================================
# Deploy IAM Agent Chat UI (Cloud Run)
# =============================================================================

# Configuration for Chat UI
SERVICE_NAME="iam-agent-chatui"
REPO_NAME="cloud-run-source-deploy"
IMAGE_REPOSITORY="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO_NAME}"

# Check and create Artifact Registry repository if not exists
if ! gcloud artifacts repositories describe "${REPO_NAME}" --project="${PROJECT_ID}" --location="${REGION}" > /dev/null 2>&1; then
    echo "📦 Creating Artifact Registry repository: ${REPO_NAME}..."
    gcloud artifacts repositories create "${REPO_NAME}" \
        --project="${PROJECT_ID}" \
        --location="${REGION}" \
        --repository-format=docker \
        --description="Repository for Cloud Run images"
else
    echo "✅ Artifact Registry repository already exists: ${REPO_NAME}"
fi

echo "🔍 Retrieving latest IAM Agent Engine agent name..."

# Get the latest Agent Engine name by directly calling the API with a Python one-liner
if ! AGENT_NAME=$(curl -s -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://${REGION}-aiplatform.googleapis.com/v1beta1/projects/${PROJECT_ID}/locations/${REGION}/reasoningEngines" \
  | python3 -c "import sys, json; print(max(json.load(sys.stdin)['reasoningEngines'], key=lambda x: x['createTime'])['name'])"); then
    echo "❌ Error: Could not automatically retrieve agent name"
    exit 1
fi

echo "✅ Agent name retrieved: ${AGENT_NAME}"

# Move to chat ui directory
cd "${SCRIPT_DIR}/frontend"

# Configure Docker authentication
echo "Configuring Docker authentication..."
gcloud auth configure-docker "${REGION}-docker.pkg.dev" --quiet

echo "Building image: ${IMAGE_REPOSITORY}/${SERVICE_NAME}:latest"
docker build --platform linux/amd64 -t ${SERVICE_NAME}:latest -f "Dockerfile" . \
&& docker tag ${SERVICE_NAME}:latest "${IMAGE_REPOSITORY}/${SERVICE_NAME}:latest" \
&& echo "Pushing image..." \
&& docker push "${IMAGE_REPOSITORY}/${SERVICE_NAME}:latest"

# Deploy Cloud Run service
echo "📤 Deploying Cloud Run service: ${SERVICE_NAME}..."
echo "NOTE: To enable IAP later, ensure 'OAuth Consent Screen' is configured in GCP Console."
echo "      For temporary public access (testing only), change '--no-allow-unauthenticated' to '--allow-unauthenticated'."

gcloud run deploy ${SERVICE_NAME} \
--image "${IMAGE_REPOSITORY}/${SERVICE_NAME}:latest" \
--platform managed \
--region "${REGION}" \
--project="${PROJECT_ID}" \
--service-account="${SERVICE_ACCOUNT}" \
--port=8080 \
--memory=1Gi \
--cpu=1 \
--timeout=3600 \
--concurrency=300 \
--min-instances=0 \
--max-instances=10 \
--session-affinity \
--ingress=all \
--no-allow-unauthenticated \
--set-env-vars="GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_REGION=${REGION},AGENT_NAME=${AGENT_NAME}"

echo "✅ ${SERVICE_NAME} deployed successfully!"
