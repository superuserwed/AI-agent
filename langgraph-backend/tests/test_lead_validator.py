import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from research_graph import extract_evidence
from tools.lead_validator import validate_leads


class LeadTests(unittest.IsolatedAsyncioTestCase):
    async def test_verified_report_and_reject_other_host(self):
        url = "https://stock.finance.sina.com.cn/stock/go.php/vReport_Show/id/1/index.phtml"
        html = (
            '<div class="content"><h1>中国巨石(600176)</h1><div class="creab">类别：公司 机构：华龙证券 研究员：张三 日期：2026-11-01</div><div class="blk_container">'
            + ("报告正文" * 100)
            + "</div></div>"
        )
        response = httpx.Response(200, content=html.encode(), request=httpx.Request("GET", url))
        with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=response)):
            accepted, rejected = await validate_leads(
                [{"url": url}, {"url": "http://127.0.0.1/a"}], "600176", "2026-12-12", []
            )
        self.assertEqual(len(accepted), 1)
        self.assertEqual(len(rejected), 1)

    async def test_appended_candidate_is_not_skipped(self):
        mats = [{"source": {"sourceId": str(i)}} for i in range(4)]
        state = {
            "material_buffer": mats,
            "evidence": [{"sourceId": str(i), "text": "x"} for i in range(3)],
            "attempts": {"parse": 1},
        }
        parser = AsyncMock(return_value={"pages": [{"sourceId": "3", "text": "x"}], "failures": []})
        with patch("research_graph.parse_research_documents", SimpleNamespace(ainvoke=parser)):
            result = await extract_evidence(state)
        self.assertEqual(parser.await_args.args[0]["materials"], mats[3:])
        self.assertEqual(len(result["evidence"]), 4)
