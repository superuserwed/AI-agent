import unittest
from datetime import date
from unittest.mock import AsyncMock, patch

from citations import normalize_citations
from providers.cninfo import select
from research_graph import collect_reports, extract_evidence
from supervisor import task_summary
from temporal import context, eligible_evidence


def row(i, title, day="2026-03-20", ticker="600176"):
    return dict(
        secCode=ticker,
        announcementTitle=title,
        announcementId=str(i),
        adjunctUrl=f"finalpage/{day}/{i}.PDF",
        secName="中国巨石",
    )


class Filings(unittest.IsolatedAsyncioTestCase):
    def test_cutoff_revision_and_identity(self):
        title = "2025年年度报告"
        rows = [
            row(1, title),
            row(2, title + "摘要"),
            row(3, title + "（修订版）", "2026-04-01"),
            row(4, "关于增持的公告", "2027-01-01"),
            row(5, "关于回购的公告", ticker="000001"),
            row(6, "2026年第三季度报告", "2026-10-20"),
            row(7, "关于回购的公告"),
        ]
        result = select(rows, "600176", date(2026, 12, 13))
        self.assertEqual(
            [m["source"]["sourceId"] for m in result], ["cninfo-3", "cninfo-6", "cninfo-7"]
        )

    async def test_disclosure_is_not_broker_research(self):
        items = select([row(1, "2025年年度报告")], "600176", date(2026, 12, 13))
        state = dict(ticker="600176", as_of="2026-12-13")
        with (
            patch("research_graph.find_reports", new=AsyncMock(return_value=([], []))),
            patch("providers.cninfo.filings", new=AsyncMock(return_value=(items, {}))),
        ):
            state.update(await collect_reports(state))
        with patch("research_graph.parse_research_documents", new=AsyncMock()) as parser:
            parser.ainvoke.return_value = dict(
                pages=[dict(sourceId="cninfo-1", page=3, text="主营业务")], failures=[]
            )
            state.update(await extract_evidence(state))
        self.assertEqual(task_summary(state)["qualified_report_count"], 0)
        pages = eligible_evidence(state)
        self.assertEqual(context(pages, state["as_of"])["latest_annual_period"], "2025-12-31")
        self.assertEqual(normalize_citations("业务[cninfo-1:p3]", pages)[1], [])
