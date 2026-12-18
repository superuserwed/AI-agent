import unittest
from unittest.mock import AsyncMock, patch

from financial_evidence import financial_evidence
from research_graph import initial_state, write_chapter


class FinancialEvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_three_statements_reach_writer_with_traceable_ids(self):
        statements = {
            "balance_sheet": {
                "status": "ok",
                "records": [
                    {
                        "REPORT_DATE": "2025-12-31",
                        "NOTICE_DATE": "2026-03-01",
                        "CURRENCY": "CNY",
                        "TOTAL_ASSETS": 100,
                        "TOTAL_LIABILITIES": 60,
                    }
                ],
            },
            "income_statement": {
                "status": "ok",
                "records": [
                    {
                        "REPORT_DATE": "2025-12-31",
                        "NOTICE_DATE": "2026-03-01",
                        "CURRENCY": "CNY",
                        "OPERATE_INCOME": 40,
                        "PARENT_NETPROFIT": 5,
                    }
                ],
            },
            "cash_flow": {
                "status": "ok",
                "records": [
                    {
                        "REPORT_DATE": "2025-12-31",
                        "NOTICE_DATE": "2026-03-01",
                        "CURRENCY": "CNY",
                        "NETCASH_OPERATE": 9,
                    }
                ],
            },
        }
        sources, rows = financial_evidence(
            "600176", {"provider": "东方财富公开财务接口", "statements": statements}
        )
        self.assertEqual(len(sources), 3)
        self.assertEqual(len(rows), 3)
        state = initial_state("600176", generate_draft=True, chapters=["financials"])
        state.update(
            company_name="测试公司",
            evidence=rows,
            retrieval_index={"collection": "test"},
            buffer={"research_partitions": {"chunks": [], "partitions": {}}},
        )
        llm = AsyncMock(return_value={"content": f"营业收入40元[{rows[1]['sourceId']}:p1]"})
        with (
            patch("research_graph.retrieve", new=AsyncMock(return_value=[])),
            patch("company_agent.generate_with_tools", new=llm),
            patch("company_agent.generate_text", new=AsyncMock(return_value='{"issues":[]}')),
        ):
            output = await write_chapter(state)
        prompt = llm.await_args.kwargs["messages"][3]["content"]
        for row in rows:
            self.assertIn(row["sourceId"], prompt)
        self.assertIn("经营活动现金流净额", prompt)
        self.assertEqual(output["chapter_drafts"][0]["invalid_references"], [])

    def test_other_providers_not_assumed_to_use_same_schema(self):
        self.assertEqual(
            financial_evidence("AAPL", {"provider": "SEC", "statements": {}}), ([], [])
        )
