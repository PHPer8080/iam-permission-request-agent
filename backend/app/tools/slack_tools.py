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

"""Slack Tools - Slack Operation Tools for Operations Agent (via slack-webhook)"""

import json
import logging
import os
import traceback
from typing import Optional

import requests
from google.cloud import functions_v2

from app.config import Config

logger = logging.getLogger(__name__)


class SlackTools:
    """Slack Notification Tool Class

    Toolset for sending notifications and approval requests to Slack.
    """

    def __init__(self):
        """Initialize"""
        self.config = Config()
        self.project_id = self.config.project_id
        self.region = self.config.region
        self.webhook_url = self.get_webhook_url()
        logger.info(f"SlackTools Initialized: webhook_url={self.webhook_url}")

    def get_cloud_function_url(self, project_id: str, function_name: str) -> Optional[str]:
        """Get Cloud Functions Gen2 URL"""
        try:
            client = functions_v2.FunctionServiceClient()
            function_path = client.function_path(project_id, self.region, function_name)
            logger.info(f"Retrieving URL from Cloud Functions API: {function_path}")
            function_obj = client.get_function(name=function_path)
            if function_obj.service_config and function_obj.service_config.uri:
                url = function_obj.service_config.uri
                logger.info(f"Successfully retrieved URL from Cloud Functions API: {url}")
                return url
            else:
                logger.warning("Cloud Function service_config.uri is empty")
                return None
        except Exception as e:
            error_detail = traceback.format_exc()
            logger.error(f"Failed to retrieve URL from Cloud Functions API: {e}")
            logger.error(f"Details: {error_detail}")
            return None

    def get_webhook_url(self) -> str:
        """Get slack-webhook URL

        Priority:
        1. SLACK_WEBHOOK_URL environment variable (Return immediately if set)
        2. Retrieve from Cloud Functions API (Fallback)

        Returns:
            str: slack-webhook URL

        Raises:
            ValueError: If SLACK_WEBHOOK_URL environment variable is not set and auto-retrieval fails
        """
        # 1. Try to get from environment variable (Highest priority)
        env_url = os.getenv("SLACK_WEBHOOK_URL")
        if env_url and ".cloudfunctions.net" not in env_url:
            # If valid URL format, use as is (No API call required)
            logger.info(f"Retrieved slack-webhook URL from environment variable: {env_url}")
            return env_url

        # 2. If old URL format, warn and re-retrieve
        if env_url and ".cloudfunctions.net" in env_url:
            logger.warning(f"Environment variable URL is in old format: {env_url}. Re-retrieving from Cloud Functions API...")

        # 3. Try to retrieve from Cloud Functions API (Fallback)
        logger.info("SLACK_WEBHOOK_URL environment variable is not set or in old format. Attempting to retrieve from Cloud Functions API...")

        webhook_url = None
        if self.project_id:
            webhook_url = self.get_cloud_function_url(self.project_id, "slack-webhook")
            if not webhook_url:
                logger.error(f"Failed to retrieve URL from Cloud Functions API. project_id={self.project_id}, region={self.region}, function_name=slack-webhook")
        else:
            logger.error("Failed to retrieve Project ID. Please check both metadata server and GOOGLE_CLOUD_PROJECT environment variable.")

        # 4. Error if still not retrieved
        if not webhook_url:
            env_url_raw = os.getenv("SLACK_WEBHOOK_URL")
            env_url_display = env_url_raw if env_url_raw and ".cloudfunctions.net" not in env_url_raw else "Not set or old format"
            error_msg = (
                "SLACK_WEBHOOK_URL environment variable is not set, and auto-retrieval failed.\n"
                f"Environment variable SLACK_WEBHOOK_URL: {env_url_display}\n"
                f"Environment variable GOOGLE_CLOUD_PROJECT: {os.getenv('GOOGLE_CLOUD_PROJECT')}\n"
                f"Environment variable GOOGLE_CLOUD_LOCATION: {os.getenv('GOOGLE_CLOUD_LOCATION')}\n"
                f"Attempted retrieval from Cloud Functions API but failed."
            )
            logger.error(error_msg)
            raise ValueError(error_msg)

        logger.info(f"Retrieved slack-webhook URL (via Cloud Functions API): {webhook_url}")
        return webhook_url

    def get_id_token(self, url: str) -> str:
        """Get ID Token for Cloud Functions authentication

        Attempts to retrieve ID token from the metadata server.
        Only works when running on GCP (Cloud Run, Cloud Functions, Vertex AI, etc.).
        """
        metadata_server_url = f"http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity?audience={url}"
        headers = {"Metadata-Flavor": "Google"}
        try:
            logger.info(f"Attempting to fetch ID token from metadata server for audience: {url}")
            response = requests.get(metadata_server_url, headers=headers, timeout=5)
            response.raise_for_status()
            token = response.text.strip()
            logger.info("Successfully fetched ID token from metadata server")
            return token
        except Exception as e:
            logger.warning(f"Failed to fetch ID token from metadata server: {e}. This is expected if running locally. Proceeding without token.")
            return ""

    def send_slack_notification(self, channel: str, message: str, approval_id: Optional[str] = None) -> str:
        """Send Slack Notification (via slack-webhook)

        Args:
            channel: Channel name or Channel ID
            message: Message text to send
            approval_id: Approval ID (If specified, sends with Approve/Reject buttons)

        Returns:
            str: JSON format result
               e.g. {"status": "success", "channel": "#gcp-notify"}
        """
        try:
            # If approval_id is specified, send in Block Kit format
            if approval_id:
                blocks = [
                    {
                        "type": "section",
                        "text": {"type": "mrkdwn", "text": message},
                    },
                    {
                        "type": "actions",
                        "elements": [
                            {
                                "type": "button",
                                "text": {"type": "plain_text", "text": "Approve"},
                                "style": "primary",
                                "value": f"approve:{approval_id}",
                            },
                        ],
                    },
                ]

                message_data = {
                    "channel": channel,
                    "blocks": blocks,
                    "type": "approval_request",
                    "approval_id": approval_id,
                }
            else:
                message_data = {
                    "channel": channel,
                    "text": message,
                    "type": "notification",
                }

            if "hooks.slack.com" in self.webhook_url:
                # Direct Slack Webhook payload
                payload = message_data
            else:
                # Cloud Functions wrapper payload
                payload = {
                    "message": json.dumps(message_data, ensure_ascii=False),
                    "secret_name": "ai_agent_notify_webhook",
                }

            headers = {}
            # Fetch ID token for authentication
            # Skip token fetching if running locally (no metadata server) and using raw Slack Webhook URL
            if "hooks.slack.com" not in self.webhook_url:
                token = self.get_id_token(self.webhook_url)
                if token:
                    headers["Authorization"] = f"Bearer {token}"
            else:
                logger.info("Using raw Slack Webhook URL, skipping ID token fetch.")

            response = requests.post(self.webhook_url, json=payload, headers=headers, timeout=10)
            response.raise_for_status()

            result = {
                "status": "success",
                "channel": channel,
            }

            logger.info(f"Slack notification sent: channel={channel}, approval_id={approval_id}")
            return json.dumps(result, ensure_ascii=False)

        except Exception as e:
            logger.error(f"Failed to send Slack notification: {e}", exc_info=True)
            return json.dumps(
                {"status": "error", "error": f"Failed to send Slack notification: {e}"},
                ensure_ascii=False,
            )
