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

"""IAM Tools - IAM Design Tools for Architect Agent"""

import logging
from typing import Optional

from google.auth import default
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

logger = logging.getLogger(__name__)


class IAMTools:
    """IAM Tools Class

    Toolset for searching IAM groups and retrieving IAM role definitions.
    """

    def __init__(self):
        """Initialize"""
        self.credentials, _ = default()
        self.iam_service = None
        self.resource_manager_service = None
        logger.info("IAMTools Initialized")

    def get_iam_service(self):
        """Get singleton instance of IAM API Service"""
        if self.iam_service is None:
            self.iam_service = build("iam", "v1", credentials=self.credentials)
        return self.iam_service

    def get_resource_manager_service(self):
        """Get singleton instance of Cloud Resource Manager API Service"""
        if self.resource_manager_service is None:
            self.resource_manager_service = build("cloudresourcemanager", "v1", credentials=self.credentials)
        return self.resource_manager_service

    def search_iam_groups(
        self,
        project_id: str,
        role: Optional[str] = None,
    ) -> str:
        """Search existing IAM groups

        Args:
            project_id: Project ID (Required)
            role: IAM Role Name (Optional)

        Returns:
            str: Search results in text format
        """
        logger.info(f"IAM group search started: project_id={project_id}, role={role}")

        try:
            resource_manager_service = self.get_resource_manager_service()

            policy = resource_manager_service.projects().getIamPolicy(resource=project_id, body={}).execute()

            groups = []
            for binding in policy.get("bindings", []):
                if role and binding.get("role") != role:
                    continue

                for member in binding.get("members", []):
                    if member.startswith("group:"):
                        group_email = member.replace("group:", "")
                        group_info = {
                            "email": group_email,
                            "role": binding.get("role"),
                        }
                        groups.append(group_info)

            if not groups and role:
                return f"No groups found with role {role} in project {project_id}."
            if not groups:
                return f"No groups found in project {project_id}."

            result_lines = [f"Groups found in project {project_id}:"]
            for group in groups:
                result_lines.append(f"- Group: {group['email']}, Role: {group['role']}")

            result = "\n".join(result_lines)
            logger.info(f"IAM group search completed: {len(groups)} groups found")
            return result

        except HttpError as e:
            logger.error(f"Cloud Identity API Error: {e.resp.status} - {e.content.decode()}")
            return f"Error: Cloud Identity API Error: {e.resp.status}"
        except Exception as e:
            logger.error(f"Unexpected Error: {e}")
            return f"Error: Unexpected Error: {e}"

    def get_iam_role_definition(self, role_name: str) -> str:
        """Get IAM Role Definition

        Args:
            role_name: IAM Role Name (e.g. "roles/viewer", "roles/editor")

        Returns:
            str: Role definition in text format
        """
        logger.info(f"Get IAM role definition started: role_name={role_name}")

        try:
            iam_service = self.get_iam_service()

            role = iam_service.roles().get(name=role_name).execute()

            result_lines = [
                f"IAM Role Definition: {role_name}",
                f"Title: {role.get('title', 'N/A')}",
                f"Description: {role.get('description', 'N/A')}",
                "",
                "Included Permissions:",
            ]

            for permission in role.get("includedPermissions", []):
                result_lines.append(f"- {permission}")

            result = "\n".join(result_lines)
            logger.info(f"Get IAM role definition completed: {role_name}")
            return result

        except HttpError as e:
            if e.resp.status == 404:
                logger.warning(f"Role {role_name} not found")
                return f"Error: Role {role_name} not found"
            logger.error(f"IAM API Error: {e.resp.status} - {e.content.decode()}")
            return f"Error: IAM API Error: {e.resp.status}"
        except Exception as e:
            logger.error(f"Unexpected Error: {e}")
            return f"Error: Unexpected Error: {e}"
