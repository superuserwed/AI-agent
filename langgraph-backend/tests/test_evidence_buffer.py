import unittest
from types import SimpleNamespace
from unittest.mock import patch

from documents import extract_pages
from evidence_buffer import partition_evidence, select_chapter


class BufferTests(unittest.TestCase):
    def test_full_text_and_multilabel(self):
        text = "公司业务收入增长。" * 3000 + "特别风险提示：需求下降。"
        items = [{"sourceId": "sina-a", "page": 1, "text": text}]
        b = partition_evidence(items)
        self.assertEqual("".join(x["text"] for x in b["chunks"]), text)
        self.assertTrue(b["partitions"]["company"])
        self.assertTrue(b["partitions"]["financials"])
        self.assertTrue(any("特别风险提示" in x["text"] for x in select_chapter(b, "risks")))

    def test_missing_match_is_explicit(self):
        self.assertEqual(
            select_chapter(
                partition_evidence([{"sourceId": "a", "page": 1, "text": "无关文字"}]), "risks"
            ),
            [],
        )

    def test_pdf_reads_all_pages_and_flags_empty(self):
        pages = [SimpleNamespace(extract_text=lambda: "x" * 5000) for _ in range(9)] + [
            SimpleNamespace(extract_text=lambda: "")
        ]
        with patch("documents.PdfReader", return_value=SimpleNamespace(pages=pages)):
            extracted, missing = extract_pages(b"fake")
        self.assertEqual(len(extracted), 9)
        self.assertEqual(len(extracted[0]["text"]), 5000)
        self.assertEqual(missing, [10])
