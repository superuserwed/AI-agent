"""Google Programmable Search adapter for existing eligible API customers."""

import os

import httpx
from langchain_core.tools import tool


@tool("google_search")
async def google_search(query: str, limit: int = 5) -> dict:
    """Search the configured Google Programmable Search engine for relevant sources."""
    key, cx = os.getenv("GOOGLE_SEARCH_API_KEY"), os.getenv("GOOGLE_SEARCH_ENGINE_ID")
    if not key or not cx:
        return {
            "status": "not_configured",
            "results": [],
            "message": "Google 搜索未配置 API key 和搜索引擎 ID",
        }
    if not query.strip() or not 1 <= limit <= 10:
        raise ValueError("搜索词或数量无效")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(
                "https://www.googleapis.com/customsearch/v1",
                params={"key": key, "cx": cx, "q": query, "num": limit},
            )
            response.raise_for_status()
            data = response.json()
        return {
            "status": "ok",
            "results": [
                {"title": i.get("title"), "url": i.get("link"), "snippet": i.get("snippet")}
                for i in data.get("items", [])
            ],
        }
    except httpx.HTTPError:
        return {
            "status": "error",
            "results": [],
            "message": "Google 搜索请求失败，请检查网络和接口权限",
        }
