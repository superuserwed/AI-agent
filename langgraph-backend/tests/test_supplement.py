import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from research_graph import initial_state, research_graph, supplement_search
from supervisor import allowed_actions
from tools.domestic_search import domestic_research_search


class SupplementTests(unittest.IsolatedAsyncioTestCase):
    async def test_graph_continues_to_supplement_when_catalogs_empty(self):
        company = AsyncMock(return_value={"company_name": "example", "ticker": "600519"})
        reports = AsyncMock(
            return_value={
                "material_buffer": [],
                "source_diagnostics": [],
                "buffer": {"reports": []},
            }
        )
        financial = AsyncMock(
            return_value={"buffer": {"reports": [], "financial_statements": {"statements": {}}}}
        )
        supplement = AsyncMock(return_value={"buffer": {"web_search": {"status": "unavailable"}}})
        with (
            patch("research_graph.resolve_company", company),
            patch("research_graph.collect_reports", reports),
            patch("research_graph.collect_financials", financial),
            patch("research_graph.supplement_search", supplement),
        ):
            result = await research_graph.ainvoke(initial_state("600519"), {"recursion_limit": 40})
        self.assertIn(
            "supplement_search", [event["action"] for event in result["supervisor_events"]]
        )
        self.assertEqual(result["next_action"], "stop")
        supplement.assert_awaited_once()

    async def test_trigger_once_and_do_not_promote_unverified(self):
        self.assertEqual(
            allowed_actions({"stage": "quality", "material_buffer": [], "attempts": {}}),
            ["supplement_search"],
        )
        self.assertEqual(
            allowed_actions(
                {"stage": "supplement", "material_buffer": [], "attempts": {"supplement": 1}}
            ),
            ["stop"],
        )
        with (
            patch(
                "research_graph.domestic_research_search",
                SimpleNamespace(
                    ainvoke=AsyncMock(
                        return_value={"status": "ok", "results": [{"url": "https://example.com"}]}
                    )
                ),
            ),
            patch(
                "research_graph.web_search",
                SimpleNamespace(ainvoke=AsyncMock(return_value={"status": "empty", "results": []})),
            ),
        ):
            state = {
                "ticker": "600519",
                "company_name": "company",
                "material_buffer": [],
                "buffer": {},
            }
            update = await supplement_search(state)
        self.assertEqual(update["material_buffer"], [])
        self.assertEqual(len(update["buffer"]["web_search"]["domestic"]["results"]), 1)

    async def test_missing_key_and_http_payload(self):
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("pathlib.Path.exists", return_value=False),
        ):
            self.assertEqual(
                (await domestic_research_search.ainvoke({"query": "test"}))["status"],
                "not_configured",
            )
        payload = {
            "code": 200,
            "data": {
                "webPages": {"value": [{"name": "r", "url": "https://example.com", "snippet": "s"}]}
            },
        }
        with (
            patch.dict("os.environ", {"BOCHA_API_KEY": "test"}),
            patch(
                "httpx.AsyncClient.post",
                new=AsyncMock(
                    return_value=httpx.Response(
                        200,
                        json=payload,
                        request=httpx.Request("POST", "https://api.bocha.cn/v1/web-search"),
                    )
                ),
            ),
        ):
            result = await domestic_research_search.ainvoke({"query": "test"})
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["results"][0]["url"], "https://example.com")
