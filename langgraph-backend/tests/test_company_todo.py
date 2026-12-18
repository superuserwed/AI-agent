import json
import unittest
from unittest.mock import AsyncMock, patch

from company_agent import run_company_agent


class CompanyTodoTests(unittest.IsolatedAsyncioTestCase):
    async def test_todo_requires_retrieved_source_and_is_returned(self):
        state = {
            "ticker": "600176",
            "company_name": "公司",
            "as_of": "2026-12-13",
            "material_buffer": [
                {"source": {"sourceId": "s1", "ticker": "600176", "published": "2026-01-01"}}
            ],
            "evidence": [{"sourceId": "s1", "page": 1, "text": "主营业务玻璃纤维"}],
        }
        skill = {"title": "公司", "chapter_guidance": "", "citation_guidance": ""}

        def call(name, args, call_id):
            return {
                "tool_calls": [
                    {"id": call_id, "function": {"name": name, "arguments": json.dumps(args)}}
                ]
            }

        responses = [
            call("update_todo", {"task": "主营业务与产品", "status": "done", "note": "s1"}, "1"),
            call("search_evidence", {"query": "玻璃"}, "2"),
            call(
                "update_todo",
                {"task": "主营业务与产品", "status": "done", "note": "主营玻璃纤维 [s1:p1]"},
                "3",
            ),
            {"content": "主营玻璃纤维 [s1:p1]"},
        ]
        with (
            patch("company_agent.normalize_citations", return_value=("主营玻璃纤维", [])),
            patch("company_agent.generate_with_tools", new=AsyncMock(side_effect=responses)),
            patch(
                "company_agent.generate_text",
                new=AsyncMock(
                    return_value=json.dumps(
                        {
                            "issues": [],
                            "checks": [
                                dict(
                                    task="主营业务与产品",
                                    supported=True,
                                    ref="s1:p1",
                                    quote="主营业务玻璃纤维",
                                    reason="产品与原文一致",
                                )
                            ],
                        }
                    )
                ),
            ),
        ):
            result = await run_company_agent(state, skill)
        todo = result["research_review"]["todos"][0]
        self.assertEqual(todo["status"], "done")
        self.assertEqual(todo["note"], "主营玻璃纤维 [s1:p1]")
        self.assertEqual(result["research_review"]["tool_calls"], 1)
        self.assertEqual(result["research_review"]["todo_updates"], 2)

    async def test_reject_keyword_only(self):
        state = dict(
            ticker="600176",
            company_name="公司",
            as_of="2026-12-13",
            evidence=[
                dict(
                    sourceId="sina-abc",
                    ticker="600176",
                    published="2026-01-01",
                    page=1,
                    text="主营业务尚未确认",
                )
            ],
        )
        task = "主营业务与产品"
        calls = [
            dict(id="1", function=dict(name="search_evidence", arguments='{"query":"主营"}')),
            dict(
                id="2",
                function=dict(
                    name="update_todo",
                    arguments=json.dumps(dict(task=task, status="done", note="玻璃 [sina-abc:p1]")),
                ),
            ),
        ]
        draft = dict(content="玻璃 [sina-abc:p1]")
        with (
            patch(
                "company_agent.generate_with_tools",
                new=AsyncMock(side_effect=[dict(tool_calls=calls), draft, draft]),
            ),
            patch("company_agent.generate_text", new=AsyncMock(return_value='{"issues":[]}')),
        ):
            result = await run_company_agent(
                state, dict(title="公司", chapter_guidance="", citation_guidance="")
            )
        self.assertEqual(result["research_review"]["todos"][0]["status"], "blocked")

    async def test_acquire_into_graph(self):
        from research_graph import initial_state, write_chapter

        state = initial_state("600176", "公司", generate_draft=True, chapters=["company"])
        source = dict(
            sourceId="sina-abc",
            ticker="600176",
            published="2026-01-01",
            kind="research-report",
            title="玻璃",
        )
        call = dict(id="1", function=dict(name="discover_reports", arguments='{"query":"玻璃"}'))
        data = dict(
            pages=[dict(sourceId="sina-abc", page=1, text="玻璃材料", title="测试")], failures=[]
        )
        draft = dict(content="待核验")
        with (
            patch("company_tools.domestic_research_search", new=AsyncMock()) as engine,
            patch(
                "company_tools.validate_leads",
                new=AsyncMock(return_value=([dict(source=source)], [])),
            ),
            patch("company_tools.parse_research_documents", new=AsyncMock()) as parser,
            patch(
                "company_agent.generate_with_tools",
                new=AsyncMock(side_effect=[dict(tool_calls=[call]), draft, draft]),
            ),
        ):
            engine.ainvoke.return_value = {"results": [{"url": "test"}]}
            parser.ainvoke.return_value = data
            result = await write_chapter(state)
        self.assertEqual(result["evidence"][0]["text"], "玻璃材料")
        self.assertEqual(result["buffer"]["reports"][0]["source"], source)
