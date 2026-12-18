import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from app import app


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_actual_progress_and_final_state(self):
        async def stream(state, config, stream_mode):
            yield "values", state
            yield (
                "updates",
                {
                    "supervisor": {
                        "supervisor_events": [{"action": "parse_documents", "reason": "读取资料"}]
                    }
                },
            )
            yield "updates", {"execute": {"status": "retrieval_partial"}}
            yield (
                "values",
                {**state, "status": "draft_complete", "chapter_drafts": [{"id": "company"}]},
            )

        with patch("app.research_graph", SimpleNamespace(astream=stream)):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as c:
                response = await c.post(
                    "/research/run-stream", json={"ticker": "600176", "generate_draft": True}
                )
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual([e["type"] for e in events], ["progress", "partial", "result"])
        self.assertEqual(events[0]["action"], "parse_documents")
        self.assertEqual(events[-1]["data"]["status"], "draft_complete")

    async def test_stop_returns_error_not_result(self):
        async def stream(state, config, stream_mode):
            yield "values", {**state, "last_error": "研报不足"}

        with patch("app.research_graph", SimpleNamespace(astream=stream)):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as c:
                response = await c.post(
                    "/research/run-stream", json={"ticker": "600176", "generate_draft": True}
                )
        self.assertEqual(json.loads(response.text)["type"], "error")
