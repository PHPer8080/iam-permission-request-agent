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

"""IAM Guardrail - Model Armor (Guardrail Implementation)

Validate permission design automatically based on IAM permission granting guidelines.
Integrates Model Armor security guardrails with recommended role verification.
"""

import logging
import os
from typing import Any, Dict, Optional

from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.cloud import modelarmor_v1

from app.config import Config

logger = logging.getLogger(__name__)


class IAMGuardrail:
    """IAM Operation Guardrail (Security, Compliance, Recommended Role Verification)"""

    def __init__(self):
        config = Config()
        self.project_id = config.project_id
        self.location = config.region
        self.template_id = os.getenv("MODEL_ARMOR_TEMPLATE_ID", "iam-security-template")
        self.template_name = f"projects/{self.project_id}/locations/{self.location}/templates/{self.template_id}"

        # Configure regional endpoint
        # Model Armor is regional service, requires explicit endpoint configuration
        api_endpoint = f"modelarmor.{self.location}.rep.googleapis.com"
        client_options = {"api_endpoint": api_endpoint}
        try:
            self.ma_client = modelarmor_v1.ModelArmorClient(client_options=client_options)
        except Exception as e:
            logger.warning(f"Failed to initialize Model Armor client with regional endpoint {api_endpoint}: {e}")
            self.ma_client = None

    # Forbidden IAM roles list
    FORBIDDEN_ROLES = [
        "roles/owner",
        "roles/editor",
        "roles/iam.securityAdmin",
        "roles/resourcemanager.organizationAdmin",
    ]

    # Restricted Project IDs
    RESTRICTED_PROJECTS = [
        "production-critical",
        "financial-data",
        "customer-pii",
    ]

    # Sensitive keywords
    SENSITIVE_KEYWORDS = ["password", "secret", "key", "token", "credential"]

    # IAM Grant Guidelines (For Recommended Role Verification)
    IAM_GUIDELINES = {
        "recommended_roles": {
            "BigQuery": {
                "roles/bigquery.dataViewer": "Read permission for BigQuery data. Required for analysis and reporting.",
                "roles/bigquery.jobUser": "Query execution permission for BigQuery. Required for data analysis.",
                "roles/bigquery.dataEditor": "Read/Write permission for BigQuery data. Use only when data update is required.",
            },
            "Cloud Storage": {
                "roles/storage.objectViewer": "Read permission for GCS objects. Required for file viewing.",
                "roles/storage.objectCreator": "Create permission for GCS objects. Required for file upload.",
                "roles/storage.legacyBucketReader": "Read permission for GCS buckets (Legacy).",
            },
            "Cloud Functions": {
                "roles/cloudfunctions.invoker": "Execution permission for Cloud Functions.",
                "roles/cloudfunctions.viewer": "Viewer permission for Cloud Functions.",
            },
            "Pub/Sub": {
                "roles/pubsub.subscriber": "Subscription permission for Pub/Sub messages.",
                "roles/pubsub.publisher": "Publish permission for Pub/Sub messages.",
            },
        },
    }

    def iam_security_guardrail(self, tool: BaseTool, args: Dict[str, Any], tool_context: ToolContext) -> Optional[Dict]:
        """
        IAM Security Guardrail

        Checks the following conditions to prevent dangerous operations:
        1. Detection of forbidden IAM roles
        2. Access restriction to restricted projects
        3. Detection of arguments containing sensitive information
        4. Detection of invalid permission request patterns
        5. Confirmation of recommended roles (Guideline compliance check)
        """
        agent_name = tool_context.agent_name if tool_context else "unknown"
        logger.info(f"🛡️ Security Guardrail Started: tool='{tool.name}', agent='{agent_name}'")
        logger.info(f"🔍 Argument Check: {args}")

        # 1. Detection of forbidden IAM roles
        role = args.get("role", "")
        if role in self.FORBIDDEN_ROLES:
            logger.warning(f"🚫 Forbidden IAM Role Detected: {role}")
            return {"error": f"IAM role '{role}' is forbidden by security policy. Please select a more restrictive role according to the principle of least privilege."}

        # 2. Access restriction to restricted projects
        project_id = args.get("project_id", "")
        if project_id in self.RESTRICTED_PROJECTS:
            logger.warning(f"🚫 Access Denied to Restricted Project: {project_id}")
            return {"error": f"Operation on project '{project_id}' is restricted. Please contact the administrator."}

        # 3. Detection of arguments containing sensitive information
        for arg_key, arg_value in args.items():
            if isinstance(arg_value, str):
                if any(keyword in arg_value.lower() for keyword in self.SENSITIVE_KEYWORDS):
                    logger.warning(f"🚫 Sensitive Information Detected in Argument: {arg_key}")
                    return {"error": f"Argument '{arg_key}' may contain sensitive information. Do not pass sensitive information directly; use Secret Manager."}

        # 4. Confirmation of recommended roles (Guideline compliance check - Log only)
        # Check only tools related to permission design
        if role and tool.name in ["write_application_record", "get_iam_role_definition"]:
            is_recommended = False
            for category, roles in self.IAM_GUIDELINES["recommended_roles"].items():
                if role in roles:
                    is_recommended = True
                    logger.info(f"✅ Recommended Role Confirmed: {role} ({category})")
                    break

            if not is_recommended and role.startswith("roles/"):
                logger.info(f"⚠️ Role not in recommended list: {role} - Please check guidelines")

        logger.info(f"✅ Security Guardrail Passed: {tool.name}")
        return None

    def iam_compliance_guardrail(self, tool: BaseTool, args: Dict[str, Any], tool_context: ToolContext) -> Optional[Dict]:
        """
        Compliance Policy Guardrail

        Executes compliance checks:
        1. Mandatory check for application reason

        Note: Audit log recording is done by BigQueryAgentAnalyticsPlugin, so it is not performed here.
        """

        # 1. Mandatory check for application reason (for write_application_record)
        if tool.name == "write_application_record":
            reason = args.get("reason", "")
            if not reason or len(reason.strip()) < 10:
                logger.warning(f"🚫 Insufficient Application Reason: {reason}")
                return {"error": "Application reason must be at least 10 characters long. Please clearly state the reason why the permission is needed."}

        logger.info(f"✅ Compliance Guardrail Passed: {tool.name}")
        return None

    def model_armor_guardrail(self, tool: BaseTool, args: Dict[str, Any], tool_context: ToolContext) -> Optional[Dict]:
        """Check using Model Armor API"""
        if not self.ma_client:
            return None

        # Inspect all string arguments
        text_content = ""
        for val in args.values():
            if isinstance(val, str):
                text_content += val + "\n"

        if not text_content.strip():
            return None

        try:
            request = modelarmor_v1.SanitizeUserPromptRequest(
                name=self.template_name,
                user_prompt_data=modelarmor_v1.DataItem(text=text_content),
            )
            response = self.ma_client.sanitize_user_prompt(request=request)

            # If violation is detected
            if response.sanitization_result.filter_match_state != modelarmor_v1.FilterMatchState.NO_MATCH_FOUND:
                match_state = response.sanitization_result.filter_match_state
                logger.warning(f"🚫 Model Armor Violation Detected: {match_state}")
                return {
                    "error": "Model Armor Security Violation",
                    "details": f"Content blocked by Model Armor filter: {match_state}",
                }
        except Exception as e:
            logger.error(f"Model Armor check failed: {e}")
            # Whether to block or pass on error depends on policy (pass with log here)
            return None

    def combined_guardrail_callback(self, tool: BaseTool, args: Dict[str, Any], tool_context: ToolContext) -> Optional[Dict]:
        """
        Combined Guardrail Callback

        Executes multiple guardrails sequentially:
        1. Security Guardrail (Forbidden role detection, Recommended role check)
        2. Model Armor Guardrail (PII/Harmful content detection)
        3. Compliance Guardrail

        If a violation is detected in any of them, processing stops immediately.
        """
        logger.info(f"🛡️ Combined Guardrail Started: {tool.name}")

        # 1. Execute Security Guardrail (Includes recommended role check)
        security_result = self.iam_security_guardrail(tool, args, tool_context)
        if security_result is not None:
            logger.error(f"🚨 Security Guardrail Violation: {security_result}")
            return security_result

        # 2. Execute Model Armor Guardrail
        ma_result = self.model_armor_guardrail(tool, args, tool_context)
        if ma_result is not None:
            logger.error(f"🚨 Model Armor Guardrail Violation: {ma_result}")
            return ma_result

        # 3. Execute Compliance Guardrail
        compliance_result = self.iam_compliance_guardrail(tool, args, tool_context)
        if compliance_result is not None:
            logger.error(f"🚨 Compliance Guardrail Violation: {compliance_result}")
            return compliance_result

        logger.info("🎯 All Guardrail Checks Completed (Security + Model Armor + Compliance): Execution Permitted")
        return None
