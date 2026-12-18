import unittest
from unittest.mock import patch

from research_graph import check_data
from tools.choice import choice_financial_metrics


class ChoiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_adapter_and_invalid_ticker(self):
        with patch(
            "tools.choice._read",
            return_value={
                "status": "ok",
                "message": "ok",
                "records": [{"indicator": "INCOMESTATEMENT_9", "value": 12.0}],
            },
        ):
            data = await choice_financial_metrics.ainvoke(
                {"ticker": "600519", "report_date": "2026-09-30"}
            )
        self.assertEqual(data["records"][0]["value"], 12.0)
        self.assertEqual(data["report_date"], "2026-09-30")
        with self.assertRaises(ValueError):
            await choice_financial_metrics.ainvoke({"ticker": "AAPL", "report_date": "2026-09-30"})

    async def test_cross_check_detects_mismatch(self):
        row = {"REPORT_DATE": "2026-09-30", "OPERATE_INCOME": 100}
        state = {
            "material_buffer": [{}],
            "buffer": {
                "financial_statements": {
                    "statements": {"income_statement": {"status": "ok", "records": [row]}}
                },
                "choice_financials": {
                    "status": "ok",
                    "report_date": "2026-09-30",
                    "records": [{"indicator": "INCOMESTATEMENT_9", "value": 120}],
                },
            },
        }
        result = await check_data(state)
        self.assertTrue(any("OPERATE_INCOME" in w for w in result["data_quality"]["warnings"]))
