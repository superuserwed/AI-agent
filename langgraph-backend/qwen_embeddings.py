"""Cloud Qwen embedding adapter; no model download required."""

import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from langchain_core.embeddings import Embeddings


def setting(name: str) -> str:
    value = os.getenv(name)
    if value:
        return value.strip()
    path = Path(__file__).resolve().parent.parent / ".env.local"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                return value.strip().strip("\"'")
    return ""


class QwenCloudEmbeddings(Embeddings):
    """LangChain embedding interface backed by Alibaba's compatible embeddings API."""

    def __init__(self, model: str = "text-embedding-v4", dimensions: int = 512):
        if dimensions not in (64, 128, 256, 512, 768, 1024, 1536, 2048):
            raise ValueError("不支持的向量维度")
        self.model, self.dimensions = model, dimensions

    def _config(self):
        key = setting("DASHSCOPE_API_KEY")
        base = setting("DASHSCOPE_BASE_URL").rstrip("/")
        if not key or not base:
            raise RuntimeError("请先配置 DASHSCOPE_API_KEY 和 DASHSCOPE_BASE_URL")
        host = urlsplit(base).hostname or ""
        if urlsplit(base).scheme != "https" or not (
            host == "dashscope.aliyuncs.com" or host.endswith(".maas.aliyuncs.com")
        ):
            raise ValueError("百炼接口地址不合法，请使用官方地域接口地址")
        return key, base + "/embeddings"

    def _decode(self, response, expected):
        response.raise_for_status()
        rows = response.json()["data"]
        if len(rows) != expected or {r.get("index") for r in rows} != set(range(expected)):
            raise ValueError("向量接口响应数量或顺序异常")
        rows = sorted(rows, key=lambda row: row["index"])
        vectors = [row["embedding"] for row in rows]
        if any(
            not isinstance(v, list)
            or len(v) != self.dimensions
            or any(not isinstance(x, (int, float)) for x in v)
            for v in vectors
        ):
            raise ValueError("向量接口响应维度异常")
        return vectors

    def embed_documents(self, texts):
        if not texts:
            return []
        key, url = self._config()
        output = []
        with httpx.Client(timeout=30) as client:
            for i in range(0, len(texts), 10):
                batch = texts[i : i + 10]
                response = client.post(
                    url,
                    headers={"Authorization": f"Bearer {key}"},
                    json={
                        "model": self.model,
                        "input": batch,
                        "dimensions": self.dimensions,
                        "encoding_format": "float",
                    },
                )
                output.extend(self._decode(response, len(batch)))
        return output

    def embed_query(self, text):
        return self.embed_documents([text])[0]
