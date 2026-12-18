import io
import unittest
import unittest.mock

from docx import Document
from skill24_compliance import scaffold, validate
from tools.word_export import export_word


class ComplianceTests(unittest.TestCase):
    def test_scaffold_never_uses_example_facts_and_blocks_unverified_model(self):
        materials = [
            {
                "source": {
                    "sourceId": "sina-abc",
                    "title": "来源",
                    "publisher": "证券",
                    "published": "2026-01-01",
                    "kind": "research-report",
                    "url": "https://example.com",
                }
            }
        ]
        drafts = [{"id": "company", "title": "公司", "text": "观点[sina-abc:p1]"}]
        evidence = [
            {"sourceId": "sina-abc", "page": 1, "text": "原文", "location_type": "html_excerpt"}
        ]
        registry, sources = scaffold(
            "600176", "中国巨石", "2026-12-12", materials, drafts, evidence
        )
        self.assertEqual(registry["vars"], {})
        self.assertEqual(registry["model"], {})
        self.assertEqual(sources["sources"]["S1"]["quote"], "")
        raw = export_word(
            "中国巨石", "600176", "2026-12-12", drafts, materials, {}, evidence, "2.4"
        )
        text = "\n".join(p.text for p in Document(io.BytesIO(raw)).paragraphs)
        self.assertIn("[S1]", text)
        self.assertIn("来源索引", text)
        audit = validate(raw, registry, sources)
        self.assertEqual(audit["status"], "blocked")
        self.assertIn("B28", [x["code"] for x in audit["blocker"]])

    def test_missing_validator_never_reports_pass(self):
        with unittest.mock.patch(
            "skill24_compliance.skill_root", return_value=__import__("pathlib").Path("not-found")
        ):
            self.assertEqual(validate(b"", {}, {})["status"], "not_run")
