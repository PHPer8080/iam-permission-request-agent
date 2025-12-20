"""Basic evaluation for IAM Agent Service"""

import pathlib

import dotenv
import pytest
from google.adk.evaluation.agent_evaluator import AgentEvaluator

pytest_plugins = ("pytest_asyncio",)


@pytest.fixture(scope="session", autouse=True)
def load_env():
    """Load environment variables"""
    dotenv.load_dotenv()


@pytest.mark.asyncio
async def test_all():
    """Evaluate basic capabilities of the agent"""
    await AgentEvaluator.evaluate(
        "app.agent",
        str(pathlib.Path(__file__).parent),
        num_runs=1,
    )
