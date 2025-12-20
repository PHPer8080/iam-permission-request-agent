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

# Agent Engine client initialization (global)
# Note: AGENT_NAME is expected to contain the Agent Engine resource name ("projects/.../reasoningEngines/...")
remote_agent = None

# Initialize Vertex AI (staging_bucket is not required for inference)
vertexai.init(project=project_id, location=region)
logger.info("Vertex AI initialization complete")

if agent_name:
    remote_agent = agent_engines.get(agent_name)
    logger.info(f"Agent Engine retrieval complete: {agent_name}")
else:
    logger.warning("AGENT_NAME environment variable is not set.")


async def send_message_to_agent(message: str, session_id: str, user_id: str) -> None:
    """Send message to Vertex AI Agent Engine and display response"""

    chat_history = cl.user_session.get("chat_history", [])
    chat_history.append({"role": "user", "content": message})
    cl.user_session.set("chat_history", chat_history)

    try:
        if not remote_agent:
            raise RuntimeError("Agent Engine is not initialized")

        logger.info(f"Sending message: message={message[:100]}..., session_id={session_id}, user_id={user_id}")

        final_response = ""
        tools_used = []
        event_count = 0

        # Create and send message for streaming response
        response_msg = cl.Message(content="")
        await response_msg.send()

        async for event in remote_agent.async_stream_query(message=message, user_id=user_id, session_id=session_id):
            event_count += 1
            if not isinstance(event, dict):
                continue

            if finish_reason := event.get("finish_reason"):
                logger.info(f"Stream finished (finish_reason: {finish_reason})")

            content = event.get("content", {})
            if not isinstance(content, dict):
                continue

            for part in content.get("parts", []):
                if not isinstance(part, dict):
                    continue

                if text := part.get("text"):
                    await response_msg.stream_token(text)
                    final_response += text

                if (func_call := part.get("function_call")) and isinstance(func_call, dict):
                    if (tool_name := func_call.get("name")) and tool_name not in tools_used:
                        tools_used.append(tool_name)
                        logger.info(f"Tool execution detected: {tool_name}")

        # Stream complete
        await response_msg.update()

        if final_response:
            # Update chat history only (message already sent)
            chat_history = cl.user_session.get("chat_history", [])
            chat_history.append({"role": "assistant", "content": final_response})
            cl.user_session.set("chat_history", chat_history)

        try:
            # Save session to memory after message is processed
            if remote_agent:
                session = await remote_agent.async_get_session(session_id=session_id, user_id=user_id)
                if session:
                    await remote_agent.async_add_session_to_memory(session=session)
                    logger.info(f"Session saved to memory successfully: session_id={session_id}")
        except Exception as e:
            logger.error(f"Error saving session to memory: {e}")

        logger.info(f"Message processing complete: events={event_count}, tools={len(tools_used)}")

    except Exception as e:
        logger.error(f"Agent communication error: {e}")
        raise


@cl.on_chat_start
async def start():
    """Initialization at start of chat"""
    user_id = f"user-{uuid.uuid4().hex[:8]}"

    # Session creation (Session on Agent Engine)
    session_id = str(uuid.uuid4())  # Fallback

    if remote_agent:
        try:
            # Create session
            session = await remote_agent.async_create_session(user_id=user_id)
            if isinstance(session, dict) and "id" in session:
                session_id = session["id"]
            else:
                logger.info(f"Created session object: {session}")
            logger.info(f"Agent Engine session creation successful: {session_id}")
        except Exception as e:
            logger.error(f"Agent Engine initialization error: {e}")

    cl.user_session.set("user_id", user_id)
    cl.user_session.set("session_id", session_id)

    logger.info(f"Session started: user_id={user_id}, session_id={session_id}")

    actions = [
        cl.Action(
            name="preset_iam_request",
            payload={"prompt": "I want to request IAM permissions."},
            label="🔐 IAM Request",
        ),
        cl.Action(
            name="preset_bigquery_read",
            payload={"prompt": f"I need BigQuery read permissions in the {project_id} project."},
            label="📊 BigQuery Read",
        ),
        cl.Action(
            name="preset_storage_access",
            payload={"prompt": "I want to request access permissions for a Cloud Storage bucket."},
            label="☁️ Storage Access",
        ),
    ]

    welcome_message = (
        "🔐 **IAM Permission Request Assistant**\n\n"
        "This is an AI agent that supports GCP IAM permission grant requests.\n\n"
        "---\n\n"
        "   • 🔐 **IAM Request** - Start a permission grant request\n"
        "   • 📊 **BigQuery Read** - Request BigQuery read permissions\n"
        "   • ☁️ **Storage Access** - Request Cloud Storage access permissions\n\n"
        "---\n\n"
        "💬 **Usage**: Select from the buttons below or type your message freely!\n\n"
        '📝 **Example**: "I want to request IAM permissions", f"I need BigQuery read permissions in the {project_id} project"'
    )

    await cl.Message(content=welcome_message, actions=actions).send()


@cl.action_callback("preset_iam_request")
@cl.action_callback("preset_bigquery_read")
@cl.action_callback("preset_storage_access")
async def on_action(action: cl.Action):
    """Processing when quick action button is clicked"""
    session_id = cl.user_session.get("session_id", "default")
    user_id = cl.user_session.get("user_id", "unknown")
    prompt = action.payload.get("prompt", "")

    logger.info(f"Action execution: {action.name}, user_id={user_id}")

    await cl.Message(content=f"📝 Executing prompt: {prompt}").send()

    processing_msg = cl.Message(content="🔍 Processing...")
    await processing_msg.send()

    try:
        await send_message_to_agent(prompt, session_id, user_id)
    except Exception as e:
        logger.error(f"Action execution error: {e}")
        await cl.Message(content=f"❌ An error occurred: {str(e)}").send()
    finally:
        await processing_msg.remove()


@cl.on_message
async def main(message: cl.Message):
    """Processing when message is received"""
    session_id = cl.user_session.get("session_id", "default")
    user_id = cl.user_session.get("user_id", "unknown")
    processing_msg = cl.Message(content="🔍 Processing...")
    await processing_msg.send()

    try:
        await send_message_to_agent(message.content, session_id, user_id)
    except Exception as e:
        logger.error(f"Message processing error: {e}")
        await cl.Message(content=f"❌ An error occurred: {str(e)}").send()
    finally:
        await processing_msg.remove()


@cl.on_chat_end
async def end():
    """Processing when chat session ends"""
    session_id = cl.user_session.get("session_id")
    user_id = cl.user_session.get("user_id")
    logger.info(f"Ending chat session: session_id={session_id}, user_id={user_id}")
