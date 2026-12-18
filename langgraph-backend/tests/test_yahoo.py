import unittest
from unittest.mock import AsyncMock, patch

import httpx
from tools.yahoo import yahoo_finance, yahoo_health


class YahooTests(unittest.IsolatedAsyncioTestCase):
    async def test_geo_block_reported_without_fetching(self):
        response = httpx.Response(403, text="Yahoo services are not available in mainland China")
        with (
            patch("httpx.AsyncClient.get", new=AsyncMock(return_value=response)),
            patch("tools.yahoo._retrieve") as fetch,
        ):
            result = await yahoo_finance.ainvoke({"ticker": "AAPL"})
        self.assertEqual(result["status"], "region_unavailable")
        fetch.assert_not_called()

    async def test_rate_limit_and_bad_payload(self):
        with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=httpx.Response(429))):
            self.assertEqual((await yahoo_health())["status"], "rate_limited")
        with patch(
            "httpx.AsyncClient.get",
            new=AsyncMock(return_value=httpx.Response(200, json={"chart": {"result": []}})),
        ):
            self.assertEqual((await yahoo_health())["status"], "error")

    async def test_good_health_and_symbol_validation(self):
        with patch(
            "httpx.AsyncClient.get",
            new=AsyncMock(
                return_value=httpx.Response(200, json={"chart": {"result": [{"meta": {}}]}})
            ),
        ):
            self.assertEqual((await yahoo_health())["status"], "ok")
        with self.assertRaises(ValueError):
            await yahoo_finance.ainvoke({"ticker": "../../other"})
