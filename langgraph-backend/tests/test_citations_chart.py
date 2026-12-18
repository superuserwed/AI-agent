import io
import unittest

from citations import normalize_citations
from docx import Document
from tools.word_export import export_word


class CitationChartTests(unittest.TestCase):
    def test_normalizes_only_real_pages(self):
        evidence = [{"sourceId": "akshare-123", "page": 1}]
        text, invalid = normalize_citations(
            "[akshare-123:1] [来源ID:akshare-123:p1] [akshare-123:2]", evidence
        )
        self.assertEqual(text.count("[akshare-123:p1]"), 2)
        self.assertIn("〔来源待核验〕", text)
        self.assertIn("akshare-123:p2", invalid)

    def test_word_has_table_chart_and_correct_citation(self):
        materials = [{"source": {"sourceId": "akshare-123", "title": "研报"}}]
        rows = [{"REPORT_DATE": "2025-12-31", "OPERATE_INCOME": 1e8, "PARENT_NETPROFIT": 2e7}]
        buffer = {
            "financial_statements": {
                "provider": "东方财富公开财务接口",
                "statements": {"income_statement": {"records": rows}},
            }
        }
        raw = export_word(
            "示例",
            "600176",
            "2026-12-12",
            [{"title": "章节", "text": "数据[akshare-123:1]"}],
            materials,
            buffer,
            [{"sourceId": "akshare-123", "page": 1}],
        )
        document = Document(io.BytesIO(raw))
        self.assertEqual(len(document.tables), 1)
        self.assertEqual(len(document.inline_shapes), 1)
        self.assertIn("〔1，第1页〕", "".join(p.text for p in document.paragraphs))

    def test_references_only_valid_cited_sources_and_financial_table_in_chapter(self):
        materials = [
            {"source": {"sourceId": "sina-unused", "title": "未引用研报"}},
            {"source": {"sourceId": "sina-first", "title": "实际引用研报"}},
            {"source": {"sourceId": "sina-bad", "title": "页码不存在"}},
        ]
        rows = [{"REPORT_DATE": "2025-12-31", "OPERATE_INCOME": 1e8, "PARENT_NETPROFIT": 2e7}]
        buffer = {
            "financial_statements": {
                "provider": "东方财富公开财务接口",
                "statements": {"income_statement": {"records": rows}},
            }
        }
        drafts = [
            {
                "id": "financials",
                "title": "财务验证与估值定位",
                "text": "数据[sina-first:p1] 错误[sina-bad:p8]",
            },
            {"id": "risks", "title": "风险因素", "text": "风险。"},
        ]
        raw = export_word(
            "示例",
            "600176",
            "2026-12-12",
            drafts,
            materials,
            buffer,
            [{"sourceId": "sina-first", "page": 1}],
        )
        document = Document(io.BytesIO(raw))
        paragraphs = "\n".join(p.text for p in document.paragraphs)
        self.assertIn("〔1，第1页〕", paragraphs)
        self.assertIn("〔来源待核验〕", paragraphs)
        self.assertIn("实际引用研报", paragraphs)
        self.assertNotIn("未引用研报", paragraphs)
        self.assertNotIn("页码不存在", paragraphs)
        from docx.oxml.ns import qn

        body = list(document.element.body)

        def text(e):
            return "".join(e.xpath(".//w:t/text()"))

        table = next(i for i, e in enumerate(body) if e.tag == qn("w:tbl"))
        financial = next(i for i, e in enumerate(body) if text(e) == "财务验证与估值定位")
        risks = next(i for i, e in enumerate(body) if text(e) == "风险因素")
        self.assertLess(financial, table)
        self.assertLess(table, risks)

    def test_three_historical_summaries_and_no_fabricated_sec_source(self):
        row = {
            "REPORT_DATE": "2025-12-31",
            "CURRENCY": "CNY",
            "OPERATE_INCOME": 100000000,
            "PARENT_NETPROFIT": 10000000,
            "TOTAL_ASSETS": 900000000,
            "TOTAL_LIABILITIES": 300000000,
            "TOTAL_EQUITY": 600000000,
            "NETCASH_OPERATE": 20000000,
            "NETCASH_INVEST": -10000000,
            "NETCASH_FINANCE": 3000000,
        }
        statements = {
            key: {"records": [row]} for key in ("income_statement", "balance_sheet", "cash_flow")
        }
        drafts = [{"id": "financials", "title": "财务验证与估值定位", "text": "财务分析待核验。"}]
        raw = export_word(
            "示例",
            "600176",
            "2026-12-12",
            drafts,
            [],
            {
                "financial_statements": {
                    "provider": "东方财富公开财务接口",
                    "statements": statements,
                }
            },
        )
        doc = Document(io.BytesIO(raw))
        self.assertEqual(len(doc.tables), 3)
        self.assertEqual(doc.tables[1].cell(1, 2).text, "9.00")
        self.assertEqual(doc.tables[2].cell(1, 3).text, "-0.10")
        foreign = export_word(
            "示例",
            "AAPL",
            "2026-12-12",
            drafts,
            [],
            {"financial_statements": {"provider": "SEC", "statements": statements}},
        )
        foreign_doc = Document(io.BytesIO(foreign))
        self.assertEqual(len(foreign_doc.tables), 0)
        self.assertNotIn("东方财富公开财务接口", "".join(p.text for p in foreign_doc.paragraphs))
