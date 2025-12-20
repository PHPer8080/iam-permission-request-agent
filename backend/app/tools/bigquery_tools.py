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

"""BigQuery Tools - BigQuery Tools for IAM Application History Management (Using Google ADK Standard BigQueryToolset)"""

import logging
import uuid
from typing import Optional

from google.adk.agents import Agent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.sessions import InMemorySessionService
from google.adk.tools.bigquery.config import BigQueryToolConfig, WriteMode
from google.adk.tools.bigquery.query_tool import execute_sql
from google.adk.tools.tool_context import ToolContext
from google.auth import default

logger = logging.getLogger(__name__)


class BigQueryTools:
    """BigQuery Tools Class

    BigQuery toolset for searching and recording IAM application history.
    """

    def __init__(self, project_id: str, dataset_id: str, table_id: str):
        """Initialize

        Args:
            project_id: BigQuery Project ID
            dataset_id: BigQuery Dataset ID (Required)
            table_id: BigQuery Table ID (Required)
        """
        self.project_id = project_id
        self.dataset_id = dataset_id
        self.table_id = table_id
        self.credentials, _ = default()
        self.tool_config = BigQueryToolConfig(
            write_mode=WriteMode.ALLOWED,
            max_query_result_rows=1000,  # Set limit for history search
        )
        self.setup_context()
        logger.info(
            f"BigQueryTools Initialized: project_id={project_id}, dataset_id={self.dataset_id}, table_id={self.table_id}"
        )

    def setup_context(self):
        """Setup Tool Execution Context"""
        session_service = InMemorySessionService()
        dummy_agent = Agent(
            name="bigquery_tool_agent", model="gemini-2.5-pro", instruction=""
        )
        session = session_service.create_session_sync(
            app_name="iam_agent_service",
            user_id="system",
            session_id="bigquery_tools_session",
        )
        invocation_context = InvocationContext(
            session_service=session_service,
            invocation_id="bigquery_tools_invocation",
            agent=dummy_agent,
            session=session,
        )
        self.tool_context = ToolContext(invocation_context=invocation_context)

    def escape_sql_string(self, value: str) -> str:
        """Safely escape SQL string literals

        Args:
            value: String to escape

        Returns:
            str: Escaped string
        """
        # BigQuery string literal escape: handle single quotes, backslashes, newlines
        escaped = (
            value.replace("\\", "\\\\")
            .replace("'", "''")
            .replace("\n", " ")
            .replace("\r", " ")
        )
        return escaped

    def execute_sql(self, query: str) -> dict:
        """Execute SQL Query

        Args:
            query: SQL query string

        Returns:
            dict: Query result
        """
        return execute_sql(
            project_id=self.project_id,
            query=query,
            credentials=self.credentials,
            settings=self.tool_config,
            tool_context=self.tool_context,
            dry_run=False,
        )

    def read_application_history(
        self,
        project_id: Optional[str] = None,
        user_email: Optional[str] = None,
        role: Optional[str] = None,
        days_back: Optional[int] = 30,
    ) -> str:
        """Search past IAM application history (Using Google ADK Standard BigQueryToolset)

        Args:
            project_id: Project ID (Optional)
            user_email: Applicant's email address (Optional)
            role: IAM Role (Optional)
            days_back: Number of days to search back (Default 30)

        Returns:
            str: Search results in text format
        """
        logger.info(
            f"IAM application history search started: project_id={project_id}, user_email={user_email}, role={role}, days_back={days_back}"
        )

        try:
            # Construct SQL Query
            conditions = []
            if project_id:
                escaped_project_id = self.escape_sql_string(project_id)
                conditions.append(f"project_id = '{escaped_project_id}'")
            if user_email:
                escaped_user_email = self.escape_sql_string(user_email)
                conditions.append(f"user_email = '{escaped_user_email}'")
            if role:
                escaped_role = self.escape_sql_string(role)
                conditions.append(f"role = '{escaped_role}'")

            where_clause = " AND ".join(conditions) if conditions else "1=1"
            days_back_value = int(days_back) if days_back else 30

            query = f"""
            SELECT
              application_id,
              project_id,
              user_email,
              role,
              status,
              reason,
              requested_at,
              approved_at,
              approved_by,
              created_at,
              updated_at
            FROM
              `{self.project_id}.{self.dataset_id}.{self.table_id}`
            WHERE
              {where_clause}
              AND created_at >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL {days_back_value} DAY)
            ORDER BY created_at DESC
            LIMIT 100
            """

            result = self.execute_sql(query)

            # Error Check
            if result.get("status") != "SUCCESS":
                error_details = result.get("error_details", "Unknown error")
                error_msg = f"BigQuery Query Error: {error_details}"
                logger.error(error_msg)
                return f"Error: {error_msg}"

            rows = result.get("rows", [])
            if not rows:
                return "No past application history found."

            result_lines = [f"Past Application History: {len(rows)} records"]
            for row in rows:
                result_lines.append(
                    f"\nApplication ID: {row.get('application_id', 'N/A')}"
                )
                result_lines.append(f"  Project: {row.get('project_id', 'N/A')}")
                result_lines.append(f"  Applicant: {row.get('user_email', 'N/A')}")
                result_lines.append(f"  Role: {row.get('role', 'N/A')}")
                result_lines.append(f"  Status: {row.get('status', 'N/A')}")
                if row.get("reason"):
                    result_lines.append(f"  Reason: {row['reason']}")
                if row.get("requested_at"):
                    result_lines.append(f"  Applied At: {row['requested_at']}")

            result = "\n".join(result_lines)
            logger.info(
                f"IAM application history search completed: {len(rows)} records found"
            )
            return result

        except Exception as e:
            logger.error(f"BigQuery Query Error: {e}", exc_info=True)
            return f"Error: BigQuery Query Error: {e}"

    def write_application_record(
        self,
        project_id: str,
        user_email: str,
        role: str,
        status: str,
        reason: Optional[str] = None,
        application_id: Optional[str] = None,
    ) -> str:
        """Save IAM Application Record and Survey Results to BigQuery (Using Google ADK Standard BigQueryToolset)

        Args:
            project_id: Project ID
            user_email: Applicant's email address
            role: Recommended IAM Role (Result of IAM Architect Agent's investigation)
            status: Application Status (pending/approved/rejected). Specify 'pending' when saving survey results.
            reason: Application reason and summary of investigation results (Optional)
            application_id: Application ID (UUID format, Optional. Automatically generated if not specified)

        Returns:
            str: Save result message
        """
        if not application_id:
            application_id = str(uuid.uuid4())
            logger.info(f"Application ID automatically generated: {application_id}")

        logger.info(
            f"IAM application record save started: application_id={application_id}, project_id={project_id}, user_email={user_email}, role={role}, status={status}"
        )

        try:
            # Construct SQL Query
            escaped_application_id = self.escape_sql_string(application_id)
            escaped_project_id = self.escape_sql_string(project_id)
            escaped_user_email = self.escape_sql_string(user_email)
            escaped_role = self.escape_sql_string(role)
            escaped_status = self.escape_sql_string(status)
            escaped_reason = self.escape_sql_string(reason or "")

            query = (
                f"INSERT INTO `{self.project_id}.{self.dataset_id}.{self.table_id}` "
                "(application_id, project_id, user_email, role, status, reason, requested_at, created_at, updated_at) "
                f"VALUES ('{escaped_application_id}', '{escaped_project_id}', '{escaped_user_email}', '{escaped_role}', '{escaped_status}', '{escaped_reason}', CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP())"
            )

            result = self.execute_sql(query)

            # Error Check
            if result.get("status") != "SUCCESS":
                error_details = result.get("error_details", "Unknown error")
                error_msg = f"BigQuery Save Error: {error_details}"
                logger.error(error_msg)
                return f"Error: {error_msg}"

            result_msg = f"Application record saved: application_id={application_id}"
            logger.info(result_msg)
            return result_msg

        except Exception as e:
            logger.error(f"BigQuery Save Error: {e}", exc_info=True)
            return f"Error: BigQuery Save Error: {e}"
