import unittest
from unittest.mock import patch

from tools.web_search import web_search


class SearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_success_and_deduplication(self):
        rows = [
            {"title": "Report", "href": "https://example.org/report", "body": "text"},
            {"title": "duplicate", "href": "https://example.org/report"},
            {"title": "redirect", "href": "/go/opaque"},
        ]
        with patch("tools.web_search.DDGS") as client:
            client.return_value.text.return_value = rows
            result = await web_search.ainvoke({"query": "Apple AAPL research", "limit": 5})
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(result["results"][0]["url"], "https://example.org/report")

    async def test_provider_error_is_visible(self):
        with patch("tools.web_search._search", side_effect=RuntimeError("offline")):
            result = await web_search.ainvoke({"query": "贵州茅台 研报"})
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["results"], [])

    async def test_empty_and_invalid_input(self):
        with patch("tools.web_search._search", return_value=[]):
            self.assertEqual((await web_search.ainvoke({"query": "none"}))["status"], "empty")
        with self.assertRaises(ValueError):
            await web_search.ainvoke({"query": " ", "limit": 5})


if __name__ == "__main__":
    unittest.main()
