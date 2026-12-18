"""Uncredentialed metasearch; results are leads, not verified research reports."""

import asyncio
from urllib.parse import urlsplit

from ddgs import DDGS
from langchain_core.tools import tool


def _search(query: str, limit: int) -> list[dict]:
    rows = DDGS(timeout=8).text(query, max_results=limit * 2, backend="auto")
    results, seen = [], set()
    for row in rows:
        url = row.get("href", "")
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc or url in seen:
            continue
        seen.add(url)
        results.append({"title": row.get("title", ""), "url": url, "snippet": row.get("body", "")})
        if len(results) == limit:
            break
    return results


@tool("web_search")
async def web_search(query: str, limit: int = 5) -> dict:
    """Find public web leads in Chinese or English, without claiming their content is verified."""
    if not query.strip() or not 1 <= limit <= 10:
        raise ValueError("搜索词或数量无效")
    try:
        results = await asyncio.to_thread(_search, query, limit)
        return {
            "provider": "DDGS 聚合搜索",
            "query": query,
            "status": "ok" if results else "empty",
            "results": results,
            "message": f"找到 {len(results)} 条完整链接，来源与正文尚待核验"
            if results
            else "未找到可用的完整链接",
        }
    except Exception:
        return {
            "provider": "DDGS 聚合搜索",
            "query": query,
            "status": "error",
            "results": [],
            "message": "搜索服务不可用、被限流或网络异常",
        }
