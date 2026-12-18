"""Bocha search: results are unverified leads, never source evidence."""

import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from langchain_core.tools import tool


@tool("domestic_research_search")
async def domestic_research_search(query: str, limit: int = 5) -> dict:
    """Search Chinese web leads via the configured Bocha Web Search API."""
    if not query.strip() or not 1 <= limit <= 10:
        raise ValueError("搜索词或数量无效")
    key = os.environ.get("BOCHA_API_KEY")
    if not key:
        path = Path(__file__).resolve().parents[2] / ".env.local"
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.startswith("BOCHA_API_KEY="):
                    key = line.partition("=")[2].strip()
                    break
    if not key:
        return {
            "provider": "博查搜索",
            "status": "not_configured",
            "results": [],
            "message": "未配置 BOCHA_API_KEY，国内搜索尚未启用",
        }
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                "https://api.bocha.cn/v1/web-search",
                headers={"Authorization": f"Bearer {key}"},
                json={"query": query, "count": limit, "summary": False},
            )
            response.raise_for_status()
            body = response.json()
        if body.get("code") != 200:
            return {
                "provider": "博查搜索",
                "status": "error",
                "results": [],
                "message": "博查接口返回错误，请检查额度或权限",
            }
        results = []
        for item in ((body.get("data") or {}).get("webPages") or {}).get("value", []):
            url = item.get("url") or ""
            parts = urlsplit(url)
            if parts.scheme in ("http", "https") and parts.hostname:
                results.append(
                    {
                        "title": item.get("name") or "",
                        "url": url,
                        "snippet": item.get("snippet") or "",
                        "published": item.get("datePublished"),
                    }
                )
        return {
            "provider": "博查搜索",
            "status": "ok" if results else "empty",
            "results": results[:limit],
            "message": f"返回 {len(results[:limit])} 条未核验网页线索",
        }
    except (httpx.HTTPError, ValueError, TypeError):
        return {
            "provider": "博查搜索",
            "status": "error",
            "results": [],
            "message": "博查搜索请求失败，请检查网络、接口权限或额度",
        }
