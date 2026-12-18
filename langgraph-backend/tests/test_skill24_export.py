import json
import unittest
from urllib.parse import unquote

import httpx
from app import app


class Skill24ExportTests(unittest.IsolatedAsyncioTestCase):
    async def test_export_runs_actual_gate(self):
        payload = {
            "ticker": "600176",
            "company_name": "示例",
            "as_of": "2026-12-12",
            "skill_version": "2.4",
            "chapter_drafts": [
                {"id": "company", "title": "公司质地", "text": "研报观点[sina-abc:p1]"}
            ],
            "material_buffer": [
                {
                    "source": {
                        "sourceId": "sina-abc",
                        "kind": "research-report",
                        "title": "示例研报",
                        "published": "2026-01-01",
                        "publisher": "示例机构",
                    }
                }
            ],
            "evidence": [{"sourceId": "sina-abc", "page": 1, "text": "原文"}],
        }
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post("/research/export-word", json=payload)
        self.assertEqual(response.status_code, 200)
        report = json.loads(unquote(response.headers["X-Skill24-Audit"]))
        self.assertEqual(report["status"], "blocked")
        self.assertIn("B28", [x["code"] for x in report["issues"]])
