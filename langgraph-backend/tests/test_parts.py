import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from company_agent import run_chapter_agent

from skills import load_chapter_skill


class Parts(unittest.IsolatedAsyncioTestCase):
    async def check_part(self, key, keyword):
        skill = load_chapter_skill(key, "2.4")
        state = dict(
            ticker="600176",
            company_name="中国巨石",
            as_of="2026-12-13",
            evidence=[
                dict(
                    sourceId="akshare-12345678901234567890",
                    ticker="600176",
                    published="2026-01-01",
                    text="公司业务",
                    page=1,
                )
            ],
        )
        with patch(
            "company_agent.generate_with_tools", new=AsyncMock(return_value={"content": "无依据"})
        ) as model:
            result = await run_chapter_agent(state, skill, key)
        review = result["research_review"]
        self.assertTrue(any(keyword in t["task"] for t in review["todos"]), review["todos"])
        self.assertTrue(all(t["status"] == "blocked" for t in review["todos"]))
        self.assertEqual(model.await_count, 2)
        self.assertEqual(review["status"], "needs_review")
        self.assertIn(skill["chapter_guidance"], model.call_args.kwargs["messages"][0]["content"])

    async def test_company(self):
        await self.check_part("company", "护城河")

    async def test_thesis(self):
        await self.check_part("thesis", "预期差")

    async def test_financials(self):
        await self.check_part("financials", "财务验证")

    async def test_risks(self):
        await self.check_part("risks", "反向对应")

    async def test_parallel_join(self):
        from research_graph import initial_state, research_graph

        state = initial_state(
            "600176",
            "中国巨石",
            generate_draft=True,
            chapters=["risks", "financials", "thesis"],
            skill_version="2.4",
        )
        state.update(stage="index", evidence=[])
        started = set()
        both = asyncio.Event()
        order = []

        async def agent(local, skill, key):
            order.append(key)
            if key in ("financials", "thesis") and not local.get("resume_review"):
                started.add(key)
                if len(started) == 2:
                    both.set()
                await asyncio.wait_for(both.wait(), 2)
            waiting = key == "financials" and not local.get("resume_review")
            return dict(
                id=key,
                title=skill["title"],
                text=key,
                invalid_references=[],
                research_review=dict(
                    status="needs_review",
                    locations=["s:p1"],
                    todos=[dict(status="waiting" if waiting else "blocked")],
                ),
            )

        with patch("research_graph.run_chapter_agent", side_effect=agent) as mock:
            result = await research_graph.ainvoke(state)
        self.assertEqual(order[2:], ["financials", "risks"])
        self.assertEqual(
            [d["id"] for d in mock.call_args.args[0]["chapter_drafts"]], ["thesis", "financials"]
        )
        self.assertEqual(result["status"], "draft_incomplete")

    async def test_scoped_tools(self):
        import json

        for key, tool, query in [
            ("thesis", "search_expectations", "预期"),
            ("risks", "search_counterevidence", "风险"),
            ("financials", "read_statements", "收入"),
        ]:
            row = dict(
                sourceId="fin-abc",
                ticker="600176",
                published="2026-01-01",
                page=1,
                text="收入预期下降风险",
                location_type="financial_record",
            )
            state = dict(
                ticker="600176",
                company_name="中国巨石",
                as_of="2026-12-13",
                evidence=[
                    row,
                    dict(row, page=2, published="2027-01-01"),
                    dict(row, page=3, ticker="600519"),
                ],
            )
            messages = [
                {
                    "tool_calls": [
                        {
                            "id": "1",
                            "function": {"name": tool, "arguments": json.dumps(dict(query=query))},
                        }
                    ]
                },
                {"content": "待核验"},
                {"content": "待核验"},
            ]
            with patch(
                "company_agent.generate_with_tools", new=AsyncMock(side_effect=messages)
            ) as model:
                result = await run_chapter_agent(state, load_chapter_skill(key, "2.4"), key)
            self.assertIn(tool, [t["function"]["name"] for t in model.call_args.kwargs["tools"]])
            self.assertEqual(
                result["research_review"]["actions"], [dict(tool=tool, query=query, hits=1)]
            )
