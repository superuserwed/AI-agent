import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from evidence_buffer import partition_evidence
from langchain_core.embeddings import Embeddings
from research_rag import (
    _store,
    build_index,
    collection_name,
    retrieve,
    semantic_clusters,
)


class FakeEmbedding(Embeddings):
    def embed_documents(self, texts):
        return [self.embed_query(t) for t in texts]

    def embed_query(self, text):
        return [1.0, 0.0] if "风险" in text else [0.0, 1.0]


class RagTests(unittest.IsolatedAsyncioTestCase):
    async def test_persistent_index_and_source_scoping(self):
        evidence = [
            {"sourceId": "sina-a", "title": "甲", "page": 1, "text": "成本风险上涨"},
            {"sourceId": "sina-b", "title": "乙", "page": 2, "text": "公司业务增长"},
            {"sourceId": "sina-c", "title": "丙", "page": 3, "text": "需求风险下降"},
            {"sourceId": "sina-d", "title": "丁", "page": 4, "text": "产能业务增长"},
        ]
        part = partition_evidence(evidence)
        with (
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp,
            patch("research_rag.INDEX_DIR", Path(tmp)),
            patch("research_rag.QwenCloudEmbeddings", FakeEmbedding),
            patch("research_rag.generate_text", new=AsyncMock(return_value="材料摘要")),
        ):
            index = await build_index("600176", part)
            self.assertEqual(index["leaf_count"], 4)
            self.assertEqual(index["summary_count"], 3)
            self.assertEqual(index["new_vectors"], 4)
            cached = await build_index("600176", part)
            self.assertEqual(cached["new_vectors"], 0)
            self.assertEqual(cached["reused_vectors"], 4)
            self.assertEqual(cached["new_summaries"], 0)
            self.assertEqual(cached["reused_summaries"], 3)
            self.assertEqual(len(index["levels"]), 2)
            stored = _store(index["collection"]).get(
                where={"node_type": "leaf"}, include=["metadatas"]
            )
            self.assertTrue(
                all(m.get("labels") and m.get("label_method") for m in stored["metadatas"])
            )
            found = await retrieve(index, part, "risks")
            self.assertIn("sina-a", [x["sourceId"] for x in found])
            self.assertTrue(all(x["text"] != "材料摘要" for x in found))
            self.assertNotEqual(index["collection"], collection_name("600519", part["chunks"]))
            self.assertTrue(any(Path(tmp).iterdir()))

    def test_semantic_groups_are_not_based_on_input_order(self):
        self.assertEqual(
            semantic_clusters([[1, 0], [0, 1], [0.99, 0.01], [0.01, 0.99]]), [[0, 2], [1, 3]]
        )
