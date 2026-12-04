"""Unit test for main.py: the app serves the chat page beside the AgentCore routes.

AgentcoreRunner and its adapters are tested in the diagrid package.

Run with: uv run python -m unittest
"""

import asyncio
import importlib
import os
import sys
import unittest
from unittest import mock

# Importing main loads the secret named by AGENT_SECRET_ARN when this is set.
os.environ.pop("AGENT_SECRET_ARN", None)


class ChatPageTest(unittest.TestCase):
    def test_main_serves_the_chat_page(self):
        import httpx
        from diagrid.agent.strands.runner import DaprWorkflowAgentRunner

        class OfflineRunner(DaprWorkflowAgentRunner):
            # The real __init__ connects to Dapr.
            def __init__(self, **kwargs):
                self._worker = True
                self._workflow_client = None

            def shutdown(self):
                pass

        sys.modules.pop("main", None)
        with mock.patch("diagrid.agent.strands.DaprWorkflowAgentRunner", OfflineRunner):
            main = importlib.import_module("main")
        app = main.app()

        async def get(path):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://localhost:8080") as client:
                return await client.get(path)

        page = asyncio.run(get("/chat"))
        self.assertEqual(page.status_code, 200)
        self.assertIn("text/html", page.headers["content-type"])
        self.assertIn("<title>Budget Planner Chat</title>", page.text)
        self.assertEqual(asyncio.run(get("/ping")).json(), {"status": "Healthy"})




if __name__ == "__main__":
    unittest.main()
