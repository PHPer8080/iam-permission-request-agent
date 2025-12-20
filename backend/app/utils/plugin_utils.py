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

"""Utility functions for plugins"""

import asyncio
import logging
from typing import Any, List, Optional

from google.adk.agents import Agent

logger = logging.getLogger(__name__)


def attach_plugins(agent: Agent, plugins: Optional[List[Any]] = None) -> Agent:
    """Register plugin callbacks to the agent (chain with existing callbacks)

    Args:
        agent: Agent to register callbacks to
        plugins: List of plugins to register

    Returns:
        Agent: Agent with plugins registered
    """
    if not plugins:
        return agent

    for plugin in plugins:
        # --- Register before_tool_callback ---
        if hasattr(plugin, "before_tool_callback"):
            original_before = agent.before_tool_callback

            async def chained_before(tool, args, tool_context):
                # Execute Plugin (Adjust argument name: args -> tool_args)
                # ADK v1.19.0: Call according to plugin signature
                await plugin.before_tool_callback(
                    tool=tool, tool_args=args, tool_context=tool_context
                )

                # Execute existing callback
                if original_before:
                    if asyncio.iscoroutinefunction(original_before):
                        # ADK spec: passing as keyword arguments is safe
                        return await original_before(tool=tool, args=args, tool_context=tool_context)
                    else:
                        return original_before(tool=tool, args=args, tool_context=tool_context)
                return None

            agent.before_tool_callback = chained_before

        # --- Register after_tool_callback ---
        if hasattr(plugin, "after_tool_callback"):
            original_after = agent.after_tool_callback

            async def chained_after(tool, args, tool_context, tool_response):
                # Execute Plugin (Adjust argument name: args -> tool_args, tool_response -> result)
                # ADK v1.19.0: Call according to plugin signature
                await plugin.after_tool_callback(
                    tool=tool,
                    tool_args=args,
                    tool_context=tool_context,
                    result=tool_response,
                )

                # Execute existing callback
                if original_after:
                    if asyncio.iscoroutinefunction(original_after):
                        return await original_after(tool, args, tool_context, tool_response)
                    else:
                        return original_after(tool, args, tool_context, tool_response)
                return None

            agent.after_tool_callback = chained_after

    return agent
