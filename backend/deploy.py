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

"""IAM Agent Service - Deployment script for Vertex AI Agent Engine"""

import importlib
import logging
import os
import sys
import tomllib
from pathlib import Path
from typing import Optional

import vertexai
from vertexai import agent_engines
from vertexai.preview.reasoning_engines import AdkApp

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def deploy_agent(
    project_id: str,
    region: str,
    display_name: str,
    service_account: str,
    bigquery_dataset: str,
    bigquery_table: str,
    staging_bucket: str,
    slack_webhook_url: str,
) -> Optional[agent_engines.AgentEngine]:
    """Deploy Agent to Vertex AI Agent Engine

    Args:
        project_id: GCP Project ID
        region: Region
        display_name: Agent Display Name
        service_account: Service Account to use (Optional)
        slack_webhook_url: URL of Slack Webhook Cloud Function (Optional)
        staging_bucket: GCS Bucket for Staging (Optional)

    Returns:
        Agent Engine resource (if deployment successful), None (if failed)
    """
    os.environ["GOOGLE_CLOUD_PROJECT"] = project_id
    os.environ["GOOGLE_CLOUD_LOCATION"] = region
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
    os.environ["SLACK_WEBHOOK_URL"] = slack_webhook_url
    os.environ["STAGING_BUCKET"] = staging_bucket

    vertexai.init(project=project_id, location=region, staging_bucket=staging_bucket)
    logger.info(f"Vertex AI Initialized: project={project_id}, location={region}, staging_bucket={staging_bucket}")

    agent_module = importlib.import_module("app.agent")

    logger.info(f"Start deployment to Agent Engine: display_name={display_name}")

    current_dir = Path(__file__).parent

    extra_packages = [str(py_file.relative_to(current_dir)) for py_file in (current_dir / "app").rglob("*.py")]
    logger.info(f"Added {len(extra_packages)} files to extra_packages")

    with open(current_dir / "pyproject.toml", "rb") as f:
        requirements = tomllib.load(f)["project"]["dependencies"]
    logger.info(f"Loaded {len(requirements)} dependencies from pyproject.toml")

    env_vars = {
        "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY": "true",
        "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "true",
        "BIGQUERY_DATASET": bigquery_dataset,
        "BIGQUERY_TABLE": bigquery_table,
        "SLACK_WEBHOOK_URL": slack_webhook_url,
        "STAGING_BUCKET": staging_bucket,
    }

    logger.info("Setting tracing environment variables: GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true, OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true")

    # Memory Bank configuration (TTL: 1 day)
    memory_bank_config = {"ttl_config": {"default_ttl": "86400s"}}

    # Initialize AdkApp
    adk_app = AdkApp(agent=agent_module.root_agent, env_vars=env_vars)

    if service_account:
        logger.info(f"service_account={service_account} was provided but ReasoningEngine.create might not support it directly. Ignoring for now.")

    # Create ReasoningEngine
    # agent_framework: Set to google-adk, so use client.agent_engines.create preferably
    # This enables ADK playground support
    try:
        client = vertexai.Client(project=project_id, location=region)

        config = {
            "staging_bucket": staging_bucket,
            "requirements": requirements,
            "env_vars": env_vars,
            "agent_framework": "google-adk",
            "display_name": display_name,
            "context_spec": {"memory_bank_config": memory_bank_config},
        }
        if extra_packages:
            config["extra_packages"] = extra_packages
        if service_account:
            config["service_account"] = service_account

        logger.info("Using client.agent_engines.create to ensure agent_framework is set to google-adk")
        remote_agent = client.agent_engines.create(
            agent=adk_app,
            config=config,
        )
    except Exception as e:
        logger.error(f"client.agent_engines.create failed: {e}")
        raise e

    if hasattr(remote_agent, "api_resource") and hasattr(remote_agent.api_resource, "name"):
        agent_engine_name = remote_agent.api_resource.name
    elif hasattr(remote_agent, "resource_name"):
        agent_engine_name = remote_agent.resource_name
    else:
        agent_engine_name = str(remote_agent)
    logger.info(f"✅ Deployment to Agent Engine completed: {agent_engine_name}")

    return remote_agent


if __name__ == "__main__":
    logger.info(f"DEBUG: sys.argv: {sys.argv}")
    if len(sys.argv) < 8:
        logger.info("Usage: python deploy.py <PROJECT_ID> <REGION> <DISPLAY_NAME> <SERVICE_ACCOUNT> <BIGQUERY_DATASET> <BIGQUERY_TABLE> <STAGING_BUCKET> <SLACK_WEBHOOK_URL>")
        sys.exit(1)

    project_id = sys.argv[1]
    region = sys.argv[2]
    display_name = sys.argv[3]
    service_account = sys.argv[4]
    bigquery_dataset = sys.argv[5]
    bigquery_table = sys.argv[6]
    staging_bucket = sys.argv[7]
    slack_webhook_url = sys.argv[8]

    deploy_agent(project_id, region, display_name, service_account, bigquery_dataset, bigquery_table, staging_bucket, slack_webhook_url)
