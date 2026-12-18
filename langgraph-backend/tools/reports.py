"""Tool 1: retrieve A-share research report metadata."""

import asyncio
from typing import Literal

from langchain_core.tools import tool
from providers.akshare_provider import search_materials


@tool("retrieve_research_reports")
async def retrieve_research_reports(
    ticker: str,
    from_date: str | None = None,
    until_date: str | None = None,
    kind: Literal["research-report", "financial-report"] | None = None,
) -> list[dict]:
    """Retrieve A-share broker report metadata by ticker and optional ISO date range. PDF availability is not verified."""
    payload = {"ticker": ticker}
    if from_date:
        payload["from"] = from_date
    if until_date:
        payload["until"] = until_date
    if kind:
        payload["kind"] = kind
    return await asyncio.to_thread(search_materials, payload)
