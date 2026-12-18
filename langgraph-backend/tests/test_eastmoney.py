import unittest
from unittest.mock import patch

import httpx
from providers import eastmoney_provider


class EastmoneyTests(unittest.IsolatedAsyncioTestCase):
    async def test_report_date_filter_and_company(self):
        rows = [
            {
                "stockCode": "600519",
                "title": "current",
                "publishDate": "2026-11-01",
                "infoCode": "AP123",
            },
            {
                "stockCode": "600519",
                "title": "future",
                "publishDate": "2026-12-12",
                "infoCode": "AP456",
            },
            {
                "stockCode": "000001",
                "title": "wrong",
                "publishDate": "2026-11-01",
                "infoCode": "AP789",
            },
        ]

        def handler(request):
            return httpx.Response(200, json={"data": rows, "TotalPage": 1})

        original = httpx.AsyncClient
        with patch(
            "providers.eastmoney_provider.httpx.AsyncClient",
            side_effect=lambda **kw: original(transport=httpx.MockTransport(handler), **kw),
        ):
            items = await eastmoney_provider.reports("600519", "2026-12-11")
        self.assertEqual([x["source"]["title"] for x in items], ["current"])
        self.assertEqual(items[0]["source"]["url"], "https://pdf.dfcfw.com/pdf/H3_AP123_1.pdf")

    async def test_statements_require_disclosure_and_no_future_revision(self):
        def handler(request):
            if request.url.path.endswith("/Index"):
                return httpx.Response(200, text='<input id="hidctype" value="4">')
            if "DateAjax" in request.url.path:
                return httpx.Response(200, json={"data": [{"REPORT_DATE": "2026-09-30"}]})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "REPORT_DATE": "2026-09-30",
                            "NOTICE_DATE": "2026-10-31",
                            "UPDATE_DATE": "2026-10-31",
                            "VALUE": 42,
                        },
                        {
                            "REPORT_DATE": "2026-09-30",
                            "NOTICE_DATE": "2026-10-31",
                            "UPDATE_DATE": "2026-12-12",
                            "VALUE": 99,
                        },
                        {
                            "REPORT_DATE": "2026-09-30",
                            "NOTICE_DATE": None,
                            "UPDATE_DATE": "2026-10-31",
                            "VALUE": 11,
                        },
                    ]
                },
            )

        original = httpx.AsyncClient
        with patch(
            "providers.eastmoney_provider.httpx.AsyncClient",
            side_effect=lambda **kw: original(transport=httpx.MockTransport(handler), **kw),
        ):
            result = await eastmoney_provider.statements("600519", "2026-12-11")
        for statement in result["statements"].values():
            self.assertEqual([row["VALUE"] for row in statement["records"]], [42])
