import unittest
from unittest.mock import patch

import httpx
from qwen_embeddings import QwenCloudEmbeddings


class QwenEmbeddingTests(unittest.TestCase):
    def test_batches_and_order(self):
        def post(client, url, **kwargs):
            inputs = kwargs["json"]["input"]
            rows = [
                {"index": i, "embedding": [float(i)] * 64} for i in reversed(range(len(inputs)))
            ]
            return httpx.Response(200, json={"data": rows}, request=httpx.Request("POST", url))

        with (
            patch(
                "qwen_embeddings.setting",
                side_effect=lambda k: {
                    "DASHSCOPE_API_KEY": "test",
                    "DASHSCOPE_BASE_URL": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                }[k],
            ),
            patch("httpx.Client.post", new=post),
        ):
            vectors = QwenCloudEmbeddings(dimensions=64).embed_documents(["a"] * 11)
        self.assertEqual(len(vectors), 11)
        self.assertEqual(vectors[1][0], 1)
        self.assertEqual(vectors[10][0], 0)

    def test_reject_wrong_host_and_dimension(self):
        with patch(
            "qwen_embeddings.setting",
            side_effect=lambda k: {
                "DASHSCOPE_API_KEY": "test",
                "DASHSCOPE_BASE_URL": "https://example.com",
            }[k],
        ):
            with self.assertRaises(ValueError):
                QwenCloudEmbeddings().embed_query("x")
        with self.assertRaises(ValueError):
            QwenCloudEmbeddings(dimensions=5)
