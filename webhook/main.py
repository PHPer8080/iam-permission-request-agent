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

import json
import logging
import sys

import functions_framework
import requests
from google.cloud import secretmanager

# Cloud Functions Gen2 sends stdout to Cloud Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", stream=sys.stdout)
logger = logging.getLogger(__name__)


def get_numeric_project_id() -> str:
    """Get Numeric Project ID"""
    metadata_server_url = "http://metadata.google.internal/computeMetadata/v1/project/numeric-project-id"
    headers = {"Metadata-Flavor": "Google"}
    response = requests.get(metadata_server_url, headers=headers, timeout=5)
    response.raise_for_status()
    return response.text.strip()


def get_secret_value(secret_path: str) -> str:
    """Get secret value from Secret Manager"""
    secret_client = secretmanager.SecretManagerServiceClient()
    response = secret_client.access_secret_version(name=secret_path)
    return response.payload.data.decode("utf-8").strip()


@functions_framework.http
def webhook_to_slack(request):
    """Webhook endpoint to send Slack notifications

    Requirements:
    - send_slack_notification: Initial Slack notification
    - send_approval_request: Send approval request as a separate post
    """
    logger = logging.getLogger()

    # Get request data
    data = request.get_json(silent=True)
    if not data:
        return json.dumps({"status": 400, "message": "Invalid JSON"}), 400

    message = data.get("message")
    secret_name = data.get("secret_name")

    if not message or not secret_name:
        return json.dumps({"status": 400, "message": "message and secret_name required"}), 400

    project_id = get_numeric_project_id()

    try:
        # Parse message data
        message_data = json.loads(message)
        message_type = message_data.get("type", "notification")
        channel = message_data.get("channel")

        # Get Webhook URL
        webhook_url_path = f"projects/{project_id}/secrets/{secret_name}/versions/latest"
        webhook_url = get_secret_value(webhook_url_path)

        # Process according to message type
        if message_type == "notification":
            # send_slack_notification: Initial Slack notification
            text = message_data.get("text", "")
            if "AI Agent Notify" not in text:
                text = f"🤖 AI Agent Notify\n\n{text}"

            payload = {"text": text}
            if channel:
                payload["channel"] = channel

            response = requests.post(webhook_url, json=payload, timeout=10)
            response.raise_for_status()

            return json.dumps({"status": 200, "message": "success"}), 200

        elif message_type == "approval_request":
            # send_approval_request: Send approval request as a separate post
            blocks = message_data.get("blocks", [])
            if not blocks:
                return json.dumps({"status": 400, "message": "blocks required for approval_request"}), 400

            # Explicitly state that it is a notification from AI Agent Notify
            if blocks and len(blocks) > 0:
                first_block = blocks[0]
                if first_block.get("type") == "section" and "text" in first_block:
                    original_text = first_block["text"].get("text", "")
                    if "AI Agent Notify" not in original_text:
                        first_block["text"]["text"] = f"🤖 *AI Agent Notify*\n\n{original_text}"

            payload = {"blocks": blocks}
            if channel:
                payload["channel"] = channel

            response = requests.post(webhook_url, json=payload, timeout=10)
            response.raise_for_status()

            return json.dumps({"status": 200, "message": "success"}), 200

        else:
            return json.dumps({"status": 400, "message": f"Unknown message type: {message_type}"}), 400

    except json.JSONDecodeError as e:
        error_msg = f"JSON parsing error: {str(e)}"
        logger.error(error_msg)
        return json.dumps({"status": 400, "message": f"Invalid JSON in message: {error_msg}"}), 400

    except requests.exceptions.HTTPError as e:
        error_msg = f"Error posting message to Slack Webhook: {str(e)}"
        logger.error(error_msg)
        if hasattr(e, "response") and e.response:
            error_detail = e.response.text
            logger.error(f"Response: {error_detail}")
            error_msg = f"{error_msg} - Response: {error_detail}"
        return json.dumps({"status": 500, "message": error_msg}), 500

    except Exception as e:
        error_msg = f"Unexpected error: {str(e)}"
        logger.error(error_msg, exc_info=True)
        return json.dumps({"status": 500, "message": error_msg}), 500
