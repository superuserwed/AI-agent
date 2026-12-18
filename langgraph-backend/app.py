"""Research adapter that routes the existing workbench contract through LangGraph."""

import asyncio
import json
import os
from typing import Any, Literal, TypedDict
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from langgraph.graph import END, START, StateGraph
from providers.akshare_provider import search_companies
from pydantic import BaseModel, Field
from research_graph import initial_state, research_graph
from skill24_compliance import scaffold, validate
from tools.reports import retrieve_research_reports
from tools.word_export import export_word
from tools.yahoo import yahoo_finance, yahoo_health


class ResearchState(TypedDict, total=False):
    operation: str
    payload: dict[str, Any]
    result: Any


async def call_provider(state: ResearchState) -> dict[str, Any]:
    if os.environ.get("RESEARCH_SOURCE") == "akshare":
        try:
            if state["operation"] == "companies":
                return {
                    "result": await asyncio.to_thread(
                        search_companies, state["payload"].get("query", "")
                    )
                }
            if state["operation"] == "materials":
                payload = state["payload"]
                result = await retrieve_research_reports.ainvoke(
                    {
                        "ticker": payload.get("ticker", ""),
                        "from_date": payload.get("from"),
                        "until_date": payload.get("until"),
                        "kind": payload.get("kind"),
                    }
                )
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
            response = await client.post(
                f"{base}/{state['operation']}", json=state["payload"], headers=headers
            )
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
    source = os.environ.get("RESEARCH_SOURCE")
    return {
        "status": "ok",
        "provider_configured": source == "akshare"
        or bool(os.environ.get("RESEARCH_PROVIDER_BASE_URL")),
        "provider_mode": "akshare"
        if source == "akshare"
        else ("proxy" if os.environ.get("RESEARCH_PROVIDER_BASE_URL") else "unconfigured"),
    }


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
    skill_version: Literal["1.0", "2.0", "2.4"] = "2.4"


class ExportWord(BaseModel):
    ticker: str = Field(pattern=r"^(?:\d{6}|[A-Za-z]{1,5}(?:[.-][A-Za-z])?)$")
    company_name: str = Field(min_length=1, max_length=100)
    as_of: str = Field(max_length=30)
    chapter_drafts: list[dict[str, Any]] = Field(min_length=1, max_length=5)
    material_buffer: list[dict[str, Any]] = Field(max_length=100)
    buffer: dict[str, Any] = Field(default_factory=dict)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    skill_version: Literal["1.0", "2.0", "2.4"] = "1.0"


@app.post("/research/export-word")
async def export_research_word(request: ExportWord):
    content = await asyncio.to_thread(
        export_word,
        request.company_name,
        request.ticker,
        request.as_of,
        request.chapter_drafts,
        request.material_buffer,
        request.buffer,
        request.evidence,
        request.skill_version,
    )
    headers = {"Content-Disposition": f'attachment; filename="research-{request.ticker}.docx"'}
    if request.skill_version == "2.4":
        registry, sources = scaffold(
            request.ticker,
            request.company_name,
            request.as_of,
            request.material_buffer,
            request.chapter_drafts,
            request.evidence,
        )
        audit = await asyncio.to_thread(validate, content, registry, sources)
        blockers = audit["blocker"]
        prioritized = [item for item in blockers if item.get("code") in ("B28", "B24", "B25")]
        prioritized.extend(item for item in blockers if item not in prioritized)
        details = {
            "status": audit["status"],
            "blocker_count": len(blockers),
            "warning_count": len(audit["warn"]),
            "issues": prioritized[:6],
        }
        headers["X-Skill24-Audit"] = quote(json.dumps(details, ensure_ascii=False))
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers=headers,
    )


@app.post("/research/run")
async def run_research(request: StartResearch):
    try:
        result = await research_graph.ainvoke(
            initial_state(
                request.ticker,
                request.company_name,
                request.depth,
                request.generate_draft,
                request.chapters,
                request.skill_version,
            ),
            {"recursion_limit": 50},
        )
        if result.get("last_error"):
            raise HTTPException(
                400 if result.get("stage") == "invalid_input" else 502,
                detail={
                    "message": result["last_error"],
                    "events": result.get("supervisor_events", []),
                },
            )
        return result
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, "研究数据服务暂不可用，请稍后重试。") from exc


@app.post("/research/run-stream")
async def run_research_stream(request: StartResearch):
    """Stream actual supervisor decisions; never expose source text in progress events."""
    try:
        state = initial_state(
            request.ticker,
            request.company_name,
            request.depth,
            request.generate_draft,
            request.chapters,
            request.skill_version,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    def line(event):
        return json.dumps(event, ensure_ascii=False, default=str) + "\n"

    async def events():
        final = state
        try:
            async for mode, data in research_graph.astream(
                state, {"recursion_limit": 50}, stream_mode=["updates", "values", "custom"]
            ):
                if mode == "custom":
                    yield line(data)
                elif mode == "values":
                    final = data
                elif mode == "updates":
                    if "supervisor" in data:
                        event = data["supervisor"].get("supervisor_events", [])
                        if event:
                            last = event[-1]
                            yield line(
                                {
                                    "type": "progress",
                                    "action": last.get("action"),
                                    "reason": last.get("reason"),
                                }
                            )
                    if "execute" in data and data["execute"].get("last_error"):
                        yield line({"type": "notice", "message": data["execute"]["last_error"]})
                    if data.get("execute", {}).get("retrieval_index"):
                        index = data["execute"]["retrieval_index"]
                        yield line(
                            {
                                "type": "index_details",
                                "new_vectors": index.get("new_vectors", 0),
                                "reused_vectors": index.get("reused_vectors", 0),
                                "new_summaries": index.get("new_summaries", 0),
                                "reused_summaries": index.get("reused_summaries", 0),
                                "levels": index.get("levels", []),
                            }
                        )
                    if data.get("execute", {}).get("status") == "retrieval_partial":
                        yield line(
                            {
                                "type": "partial",
                                "action": "index_materials",
                                "message": "部分摘要未生成，已使用可用索引继续。",
                            }
                        )
            if final.get("last_error"):
                yield line({"type": "error", "message": final["last_error"]})
            else:
                yield line({"type": "result", "data": final})
        except Exception:
            yield line({"type": "error", "message": "研究服务执行失败，请查看后端日志或稍后重试。"})

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/{operation}")
async def research(operation: str, request: Request):
    if operation not in OPERATIONS:
        raise HTTPException(404, "未知操作")
    payload = await request.json()
    if not isinstance(payload, dict):
        raise HTTPException(400, "请求必须是 JSON 对象")
    state = await graph.ainvoke({"operation": operation, "payload": payload})
    return state["result"]
