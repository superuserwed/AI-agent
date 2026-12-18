"""Tool 2: read report PDF pages and preserve source IDs and page locations."""

from typing import Any

from documents import read_reports
from langchain_core.tools import tool


@tool("parse_research_documents")
async def parse_research_documents(materials: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract readable text and page numbers from up to three report PDF sources; return failures separately."""
    pages, failures = await read_reports(materials)
    return {"pages": pages, "failures": failures}
