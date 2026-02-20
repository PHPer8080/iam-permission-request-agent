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

"""IAM Agent ChatUI - Chainlit Frontend Application

A Chainlit application that communicates directly with the IAM Agent Service
deployed on Vertex AI Agent Engine.
"""

import logging
import os
import uuid

import chainlit as cl
import vertexai
from vertexai import agent_engines

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

project_id = os.getenv("GOOGLE_CLOUD_PROJECT")
region = os.getenv("GOOGLE_CLOUD_REGION")
agent_name = os.getenv("AGENT_NAME")

# Initialize Vertex AI (staging_bucket is not required for inference)
vertexai.init(project=project_id, location=region)
logger.info("Vertex AI initialization complete")

remote_agent = None
# Extract Agent Engine ID from resource name (e.g. "projects/.../reasoningEngines/123" -> "123")
# This is used as app_name for Memory Bank (matches GOOGLE_CLOUD_AGENT_ENGINE_ID on server)
agent_engine_id = agent_name.split("/")[-1] if agent_name and "/" in agent_name else agent_name
if agent_name:
    remote_agent = agent_engines.get(agent_name)
    logger.info(f"Agent Engine retrieval complete: {agent_name}, engine_id={agent_engine_id}")
else:
    logger.warning("AGENT_NAME environment variable is not set.")


@cl.on_chat_start
async def start():
    """Initialization at start of chat"""
    user_id = f"user-{uuid.uuid4().hex[:8]}"

    if not remote_agent:
        logger.warning("Agent Engine is not initialized. Session creation skipped.")
        cl.user_session.set("user_id", user_id)
        cl.user_session.set("session_id", None)
        await cl.Message(content="Agent Engine is not initialized. Please check the configuration.").send()
        return

    session = await remote_agent.async_create_session(
        user_id=user_id,
        state={"user_id": user_id},
    )
    session_id = session["id"]

    cl.user_session.set("user_id", user_id)
    cl.user_session.set("session_id", session_id)

    logger.info(f"Session created: user_id={user_id}, session_id={session_id}")

    welcome_message = (
        "🔐 **IAM Permission Request Assistant**\n\n"
        "This is an AI agent that supports GCP IAM permission grant requests.\n\n"
        "💬 **Usage**: Type your message freely!\n"
        '📝 **Example**: "I want to request IAM permissions", "I need BigQuery read permissions"'
    )

    await cl.Message(content=welcome_message).send()


@cl.on_message
async def main(message: cl.Message):
    """Processing when message is received"""
    session_id = cl.user_session.get("session_id")
    user_id = cl.user_session.get("user_id")

    if not remote_agent or not session_id:
        await cl.Message(content="Agent Engine is not initialized.").send()
        return

    response_msg = cl.Message(content="")
    await response_msg.send()

    try:
        async for event in remote_agent.async_stream_query(
            message=message.content, user_id=user_id, session_id=session_id
        ):
            if not isinstance(event, dict):
                continue
            content = event.get("content")
            if not isinstance(content, dict):
                continue
            for part in content.get("parts", []):
                if isinstance(part, dict) and (text := part.get("text")):
                    await response_msg.stream_token(text)

        await response_msg.update()
        await remote_agent.async_add_session_to_memory(
            session={"user_id": user_id, "id": session_id, "app_name": agent_engine_id}
        )
        logger.info(f"Session saved to Memory Bank: session_id={session_id}")
    except Exception as e:
        logger.error(f"Agent communication error: {e}")
        await cl.Message(content=f"An error occurred: {str(e)}").send()
