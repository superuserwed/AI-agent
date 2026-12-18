import unittest
from unittest.mock import AsyncMock, patch

import httpx
from app import app
from research_graph import initial_state, write_chapter
from supervisor import supervise

from skills import load_chapter_skill


class SkillVersionTests(unittest.IsolatedAsyncioTestCase):
    def test_distinct_content_and_validation(self):
        v1 = load_chapter_skill("company", "1.0")
        v2 = load_chapter_skill("company", "2.0")
        self.assertNotEqual(v1["chapter_guidance"], v2["chapter_guidance"])
        self.assertIn("global_guidance", v2)
        self.assertIn("orchestration_guidance", v2)
        self.assertNotIn("global_guidance", v1)
        with self.assertRaises(ValueError):
            initial_state("600519", skill_version="3.0")

    async def test_chapter_receives_selected_guidance(self):
        for version in ("1.0", "2.0"):
            state = initial_state(
                "600519", generate_draft=True, chapters=["company"], skill_version=version
            )
            state.update(
                company_name="测试公司",
                evidence=[
                    {
                        "sourceId": "akshare-abc",
                        "page": 1,
                        "ticker": "600519",
                        "published": "2025-01-01",
                        "text": "公司业务测试原文",
                    }
                ],
            )
            generate = AsyncMock(
                side_effect=[
                    {
                        "tool_calls": [
                            {
                                "id": "1",
                                "function": {
                                    "name": "search_evidence",
                                    "arguments": '{"query":"公司业务"}',
                                },
                            }
                        ]
                    },
                    {"content": "测试内容 [akshare-abc:p1]"},
                    {"content": "测试内容 [akshare-abc:p1]"},
                ]
            )
            with (
                patch("company_agent.generate_with_tools", generate),
                patch("company_agent.generate_text", AsyncMock(return_value='{"issues":[]}')),
            ):
                result = await write_chapter(state)
            prompt = generate.await_args.kwargs["messages"][0]["content"]
            self.assertIn(f"Skill版本:{version}", prompt)
            if version == "2.0":
                self.assertIn("研报写作总编排（Yanbao Writer v2.2）", prompt)
                self.assertIn("ch0", prompt)
            self.assertEqual(result["chapter_drafts"][0]["invalid_references"], [])

    async def test_api_passes_version_to_graph(self):
        graph = AsyncMock(return_value={"skill_version": "2.0", "status": "started"})
        with patch("app.research_graph.ainvoke", graph):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/research/run", json={"ticker": "600519", "skill_version": "2.0"}
                )
                invalid = await client.post(
                    "/research/run", json={"ticker": "600519", "skill_version": "3.0"}
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(graph.await_args.args[0]["skill_version"], "2.0")
        self.assertEqual(invalid.status_code, 422)

    async def test_supervisor_rules_and_model_decision(self):
        result = await supervise({"stage": "start"})
        self.assertEqual(result["next_action"], "resolve_company")
        self.assertEqual(result["supervisor_events"][-1]["decision_by"], "rules")
        with patch(
            "supervisor.generate_text",
            AsyncMock(return_value='{"action":"retry_reports","reason":"暂时错误"}'),
        ):
            result = await supervise(
                {"stage": "reports", "last_error": "临时网络错误", "attempts": {"reports": 1}}
            )
        self.assertEqual(result["next_action"], "retry_reports")
        self.assertEqual(result["supervisor_events"][-1]["decision_by"], "model")
