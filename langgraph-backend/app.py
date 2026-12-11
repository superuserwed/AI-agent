"""Research adapter that routes the existing workbench contract through LangGraph."""
import os
import asyncio
from typing import Any, TypedDict, Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from langgraph.graph import END, START, StateGraph
from akshare_provider import search_companies
from tools.reports import retrieve_research_reports
from research_graph import initial_state, research_graph
from pydantic import BaseModel, Field
from fastapi.responses import Response
from tools.word_export import export_word
from tools.yahoo import yahoo_health, yahoo_finance


class ResearchState(TypedDict, total=False):
    operation: str
    payload: dict[str, Any]
    result: Any


async def call_provider(state: ResearchState) -> dict[str, Any]:
    if os.environ.get("RESEARCH_SOURCE") == "akshare":
        try:
            if state["operation"] == "companies":
                return {"result": await asyncio.to_thread(search_companies, state["payload"].get("query", ""))}
            if state["operation"] == "materials":
                payload = state["payload"]
                result = await retrieve_research_reports.ainvoke({"ticker": payload.get("ticker", ""), "from_date": payload.get("from"), "until_date": payload.get("until"), "kind": payload.get("kind")})
                return {"result": result}
            raise HTTPException(501, "当前真实数据模式仅支持公司搜索与研报推荐。")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(502, "东方财富数据暂不可用，请稍后重试。") from exc
    base = os.environ.get("RESEARCH_PROVIDER_BASE_URL", "").rstrip("/")
    if not base:
        raise HTTPException(503, "请配置 RESEARCH_PROVIDER_BASE_URL；当前没有真实数据服务。")
    headers = {}
    token = os.environ.get("RESEARCH_PROVIDER_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with httpx.AsyncClient(timeout=50, follow_redirects=False) as client:
            response = await client.post(f"{base}/{state['operation']}", json=state["payload"], headers=headers)
            response.raise_for_status()
            return {"result": response.json()}
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "研究数据服务不可用或响应无效。") from exc


builder = StateGraph(ResearchState)
builder.add_node("research_provider", call_provider)
builder.add_edge(START, "research_provider")
builder.add_edge("research_provider", END)
graph = builder.compile()
app = FastAPI(title="研序 LangGraph 研究适配服务")
OPERATIONS = {"companies", "materials", "integrate", "draft", "followup"}


@app.get("/health")
async def health():
    return {"status": "ok", "provider_configured": bool(os.environ.get("RESEARCH_PROVIDER_BASE_URL"))}


@app.get("/providers/yahoo/health")
async def yahoo_provider_health():
    return await yahoo_health()


@app.get("/providers/yahoo/{ticker}")
async def yahoo_provider_data(ticker: str):
    try:
        return await yahoo_finance.ainvoke({"ticker": ticker})
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


class StartResearch(BaseModel):
    ticker: str = Field(pattern=r"^(?:\d{6}|[A-Za-z]{1,5}(?:[.-][A-Za-z])?)$")
    company_name: str = ""
    depth: str | None = None
    generate_draft: bool = False
    chapters: list[str] | None = None
    skill_version: Literal["1.0", "2.0"] = "1.0"


class ExportWord(BaseModel):
    ticker: str = Field(pattern=r"^(?:\d{6}|[A-Za-z]{1,5}(?:[.-][A-Za-z])?)$")
    company_name: str = Field(min_length=1, max_length=100)
    as_of: str = Field(max_length=30)
    chapter_drafts: list[dict[str, Any]] = Field(min_length=1, max_length=5)
    material_buffer: list[dict[str, Any]] = Field(max_length=30)


@app.post("/research/export-word")
async def export_research_word(request: ExportWord):
    content = await asyncio.to_thread(export_word, request.company_name, request.ticker, request.as_of, request.chapter_drafts, request.material_buffer)
    return Response(content=content, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", headers={"Content-Disposition": f'attachment; filename="research-{request.ticker}.docx"'})


@app.post("/research/run")
async def run_research(request: StartResearch):
    try:
        result = await research_graph.ainvoke(initial_state(request.ticker, request.company_name, request.depth, request.generate_draft, request.chapters, request.skill_version), {"recursion_limit": 40})
        if result.get("last_error"):
            raise HTTPException(400 if result.get("stage") == "invalid_input" else 502, detail={"message": result["last_error"], "events": result.get("supervisor_events", [])})
        return result
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, "研究数据服务暂不可用，请稍后重试。") from exc


@app.post("/{operation}")
async def research(operation: str, request: Request):
    if operation not in OPERATIONS:
        raise HTTPException(404, "未知操作")
    payload = await request.json()
    if not isinstance(payload, dict):
        raise HTTPException(400, "请求必须是 JSON 对象")
    state = await graph.ainvoke({"operation": operation, "payload": payload})
    return state["result"]
