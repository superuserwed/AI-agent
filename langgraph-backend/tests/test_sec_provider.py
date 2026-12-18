import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app import StartResearch
from providers import sec_provider
from research_graph import collect_financials, initial_state


class SecTests(unittest.IsolatedAsyncioTestCase):
    def test_us_symbol_validation_and_resolution(self):
        self.assertEqual(StartResearch(ticker="aapl").ticker, "aapl")
        self.assertEqual(initial_state("aapl")["ticker"], "AAPL")
        with patch(
            "providers.sec_provider.company_index",
            return_value={"0": {"ticker": "AAPL", "title": "APPLE INC", "cik_str": 320193}},
        ):
            self.assertEqual(sec_provider.resolve_us("aapl")["cik"], "0000320193")

    async def test_facts_respect_filing_date(self):
        data = {
            "facts": {
                "us-gaap": {
                    "Assets": {
                        "units": {
                            "USD": [
                                {
                                    "end": "2025-09-30",
                                    "filed": "2025-10-31",
                                    "form": "10-K",
                                    "val": 42,
                                },
                                {
                                    "end": "2026-09-30",
                                    "filed": "2026-10-31",
                                    "form": "10-K",
                                    "val": 99,
                                },
                            ]
                        }
                    }
                }
            }
        }
        with patch("providers.sec_provider.get_json", return_value=data):
            result = await sec_provider.financials(
                {"ticker": "AAPL", "cik": "0000320193"}, "2026-01-01"
            )
        records = result["statements"]["balance_sheet"]["records"]
        self.assertEqual([r["val"] for r in records], [42])
        self.assertEqual(result["statements"]["cash_flow"]["status"], "empty")

    async def test_domestic_catalog_fallback(self):
        item = {"source": {"title": "test report", "url": "https://example.com/report.pdf"}}

        async def empty_search(*args, **kwargs):
            return {"status": "empty", "results": []}

        async def financials(*args, **kwargs):
            return {"statements": {}}

        with (
            patch.dict("os.environ", {"RESEARCH_WEB_SEARCH": "1"}),
            patch("research_graph.web_search", SimpleNamespace(ainvoke=empty_search)),
            patch(
                "research_graph.search_financial_statements", SimpleNamespace(ainvoke=financials)
            ),
        ):
            result = await collect_financials(
                {
                    "ticker": "600519",
                    "company_name": "company",
                    "as_of": "2026-12-11",
                    "material_buffer": [item],
                }
            )
        domestic = result["buffer"]["web_search"]["domestic"]
        self.assertEqual(domestic["status"], "ok")
        self.assertIn("回退", domestic["provider"])
        self.assertEqual(domestic["results"][0]["url"], item["source"]["url"])
