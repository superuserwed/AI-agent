import unittest

from company_agent import search_evidence
from evidence_buffer import partition_evidence
from research_rag import _make_nodes, collection_name, temporal_clusters
from temporal import context, eligible_evidence, rank, tag, validate_time

T0 = "2026-12-13"
old = tag(
    dict(
        sourceId="fin-a",
        ticker="600176",
        page=1,
        text="营业收入100",
        published="2026-03-01",
        report_period="2025-12-31",
        location_type="financial_record",
    )
)
new = dict(old, page=2, text="营业收入120", published="2026-10-30", report_period="2026-09-30")
plan = tag(
    dict(sourceId="sina-b", ticker="600176", page=1, text="预计营业收入150", published="2026-11-22")
)
rows = [old, new, plan]


class TimeTests(unittest.TestCase):
    def test_cutoff_and_revisions(self):
        future = [
            dict(old, **kwargs)
            for kwargs in [
                dict(published=None),
                dict(published="2027-01-01"),
                dict(updated_at="2027-01-01"),
                dict(ticker="600519"),
                dict(report_period="2026-12-31"),
            ]
        ]
        result = eligible_evidence(dict(ticker="600176", as_of=T0, evidence=rows + future))
        self.assertEqual(len(result), 3)
        self.assertEqual(context(result, T0)["latest_financial_period"], "2026-09-30")
        self.assertEqual(context(result, T0)["latest_annual_period"], "2025-12-31")

    def test_tool(self):
        result = search_evidence(rows, "收入", "latest", cutoff=T0)
        self.assertEqual(result["items"][0]["report_period"], "2026-09-30")
        self.assertEqual(rank(rows, "forecast"), [plan])
        self.assertEqual(rank(rows, "historical", "2025"), [old])
        self.assertEqual(rank(rows, "trend"), [new, old])
        event = dict(plan, temporal_type="event", effective_at="2027-01-01")
        self.assertEqual(rank([event], "latest", cutoff=T0), [])
        self.assertEqual(rank([event], "event", cutoff=T0), [event])

    def test_claims(self):
        self.assertTrue(validate_time("目前营业收入100[fin-a:p1]", rows, rows, T0))
        self.assertTrue(validate_time("目前营业收入150[sina-b:p1]", rows, rows, T0))
        self.assertFalse(
            validate_time("2025年营业收入100[fin-a:p1]。预计营业收入150[sina-b:p1]", rows, rows, T0)
        )

    def test_cluster_boundaries(self):
        chunks = partition_evidence(rows + [dict(new, page=3)])["chunks"]
        nodes = _make_nodes(chunks)
        groups = temporal_clusters(nodes, {key: [1.0, 0.0] for key, _ in nodes})
        self.assertEqual(groups, [[1, 3]])
        self.assertNotEqual(
            collection_name("600176", chunks),
            collection_name("600176", [dict(c, report_period="") for c in chunks]),
        )


class GraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_final_graph_blocks_stale_claim(self):
        from research_graph import initial_state, research_graph

        state = initial_state("600176", generate_draft=True, chapters=["company"])
        state.update(
            stage="write",
            chapter_index=1,
            as_of=T0,
            evidence=rows,
            chapter_drafts=[dict(id="company", text="当前营业收入100[fin-a:p1]")],
        )
        result = await research_graph.ainvoke(state)
        self.assertEqual(result["status"], "draft_incomplete")
        self.assertIn("company", result["temporal_issues"])
