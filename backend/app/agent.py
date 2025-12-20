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

"""IAM Agent Service - Agent Integrated Application (Integration of all agents)"""

import logging
import os

import vertexai
from google.adk.agents import Agent, SequentialAgent
from google.adk.plugins.bigquery_agent_analytics_plugin import BigQueryAgentAnalyticsPlugin
from google.adk.tools import FunctionTool
from google.adk.tools.preload_memory_tool import PreloadMemoryTool

from app.agents.architect_agent import create_architect_agent
from app.agents.ops_agent import create_ops_agent
from app.agents.reception_agent import create_reception_agent
from app.config import Config
from app.guards.iam_guardrail import IAMGuardrail
from app.tools.bigquery_tools import BigQueryTools
from app.tools.iam_tools import IAMTools
from app.tools.slack_tools import SlackTools
from app.utils.plugin_utils import attach_plugins

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

config = Config()
os.environ["GOOGLE_CLOUD_PROJECT"] = config.project_id
os.environ["GOOGLE_CLOUD_LOCATION"] = config.region
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
# SLACK_WEBHOOK_URL is expected to be set in environment variables (e.g. from deploy.py)

vertexai.init(project=config.project_id, location=config.region, staging_bucket=config.staging_bucket)
logger.info(f"Vertex AI Initialized: project={config.project_id}, location={config.region}, staging_bucket={config.staging_bucket}")

bq_tools = BigQueryTools(
    project_id=config.project_id,
    dataset_id=config.bq_log_dataset,
    table_id=config.bq_table,
)
iam_tools = IAMTools()
slack_tools = SlackTools()
logger.info("All tools initialized")

reception_tools = [
    FunctionTool(bq_tools.read_application_history),
]

architect_tools = [
    FunctionTool(iam_tools.search_iam_groups),
    FunctionTool(iam_tools.get_iam_role_definition),
]

ops_tools = [
    FunctionTool(bq_tools.write_application_record),
    FunctionTool(slack_tools.send_slack_notification),
]

guardrail = IAMGuardrail()
logger.info("IAMGuardrail initialized")

# Initialize BigQuery Analytics Plugin
# Manually set callback for sub-agent coordination
bigquery_plugin = BigQueryAgentAnalyticsPlugin(
    project_id=config.project_id,
    dataset_id=config.bq_log_dataset,
    table_id=config.bq_log_table,
)
logger.info("BigQueryAgentAnalyticsPlugin initialized")


def combined_before_tool_callback(tool, args=None, tool_args=None, tool_context=None, **kwargs):
    """Integrate multiple before_tool_callbacks"""
    actual_args = tool_args if tool_args is not None else args
    if actual_args is None:
        actual_args = {}

    guardrail_result = guardrail.combined_guardrail_callback(
        tool=tool,
        args=actual_args,
        tool_context=tool_context,
    )
    return guardrail_result


reception_agent = create_reception_agent(
    tools=reception_tools,
    plugins=[bigquery_plugin],
)
architect_agent = create_architect_agent(
    tools=architect_tools,
    plugins=[bigquery_plugin],
)
ops_agent = create_ops_agent(
    tools=ops_tools,
    plugins=[bigquery_plugin],
    before_tool_callback=combined_before_tool_callback,
)
architect_ops_sequence = SequentialAgent(
    name="architect_ops_sequence",
    sub_agents=[architect_agent, ops_agent],
    description="Sequential workflow from IAM Architect Agent to Operations Agent (Investigation -> Recording/Notification)",
)
logger.info(f"Agent Initialization Completed: Reception({len(reception_tools)} tools), Architect({len(architect_tools)} tools), Ops({len(ops_tools)} tools)")

root_instruction = """
You are an integrated agent supporting GCP IAM permission grant requests.
Delegate to the appropriate specialized agent according to the user's question.

**📋 Available Specialized Agents**:

1. **Reception Agent (Reception & Hearing)**
   - Understanding user request content
   - Collecting missing information (Project ID, role, duration, background, etc.)
   - **Checking past application history (Mandatory)**

2. **Architect-Ops Sequence (SequentialAgent)**
   - **IAM Architect Agent (Permission Design)**: Permission investigation and group investigation based on history information (Parallel execution) -> Summarize investigation results clearly
   - **Operations Agent (Execution & Recording)**: Save investigation results as history -> Slack notification (Notify person in charge)
   - **Important**: Due to SequentialAgent, Operations Agent is executed **automatically** after IAM Architect Agent processing is complete.

**🔄 Standard Process Flow (Mandatory Order & Automatic Execution)**:

1. **Reception Agent**: Hearing user requirements -> Checking past application history -> **Automatically** delegate to Architect-Ops Sequence
2. **Architect-Ops Sequence (SequentialAgent)**:
   - **Step 1: IAM Architect Agent**: Permission investigation and group investigation based on history information (Parallel execution) -> **Summarize investigation results clearly**
     - **Important**: IAM Architect Agent must summarize investigation results in the following format clearly:
       * project_id, user_email, recommended role, recommended group, application reason, recommendation reason
   - **Step 2: Operations Agent**: **Must** save investigation results as history -> **Must** send Slack notification
     - **Important**: Operations Agent must check investigation results received from IAM Architect Agent, and extract missing information from previous agent conversation history if any.

**🎯 Routing Rules (Automatic Execution)**:

- **If user requirement hearing & history check are needed** -> Delegate to Reception Agent
- **When Reception Agent completes history check, automatically delegate to Architect-Ops Sequence** (Do not confirm with applicant)
- **Within Architect-Ops Sequence**: Due to SequentialAgent, Operations Agent is executed **automatically** after IAM Architect Agent processing is complete (Do not confirm with applicant)
- **Operations Agent must execute history saving and Slack notification**

**⚠️ Important / Mandatory Items**:
- Coordination between agents must be executed **automatically** in the above order.
- When Reception Agent completes history check, **automatically** delegate to Architect-Ops Sequence (Do not confirm with applicant).
- **SequentialAgent Behavior**: Within Architect-Ops Sequence, Operations Agent is executed **automatically** when IAM Architect Agent processing is complete (Do not confirm with applicant).
- **IAM Architect Agent**: When investigation is complete, **must** summarize investigation results clearly.
  - Investigation results must include: project_id, user_email, recommended role, recommended group, application reason, recommendation reason
  - Do not end processing without summarizing investigation results.
- **Operations Agent**: When receiving investigation results from IAM Architect Agent, **must** check content and extract missing information from previous agent conversation history if any.
- Operations Agent **must** execute history saving and Slack notification.
- Even if the applicant does not know about permissions, pass the recommended role investigated by IAM Architect Agent to Operations Agent.
- Each agent must process based on results from the previous agent.

**🚫 Absolute Prohibitions**:
- **Speaking about history content to the applicant** (History is for internal reference only)
- **Asking back to the applicant based on history content**
- **Presenting permission names or confirming permissions to the applicant**
- **Asking the applicant confirmation like "May I proceed with this role?"**
- Ask back only when information necessary to present required group and permission to the person in charge (Project ID, User Email, Application Reason) is missing.
"""

root_agent = Agent(
    name="iam_agent_service",
    model="gemini-2.5-pro",
    instruction=root_instruction,
    tools=[PreloadMemoryTool()],
    sub_agents=[reception_agent, architect_ops_sequence],
)
if bigquery_plugin:
    attach_plugins(root_agent, [bigquery_plugin])
