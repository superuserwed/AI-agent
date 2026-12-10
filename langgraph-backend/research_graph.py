"""Minimal per-request graph: resolve ticker, fetch reports, collect materials."""
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from akshare_provider import search_companies
from tools.reports import retrieve_research_reports
from tools.document_parser import parse_research_documents
from llm import generate_text
from skills import CHAPTERS, load_chapter_skill
from supervisor import supervise
from report_sources import find_reports


class ResearchState(TypedDict, total=False):
    ticker: str
    company_name: str
    depth: str | None
    as_of: str
    chapters: list[str]
    material_buffer: list[dict[str, Any]]
    status: str
    generate_draft: bool
    evidence: list[dict[str, Any]]
    document_errors: list[dict[str, str]]
    chapter_drafts: list[dict[str, Any]]
    chapter_index: int
    stage: str
    attempts: dict[str, int]
    last_error: str | None
    next_action: str
    supervisor_events: list[dict[str, str]]
    source_diagnostics: list[dict[str, Any]]


async def resolve_company(state: ResearchState) -> dict:
    matches = await asyncio.to_thread(search_companies, state["ticker"])
    exact = [item for item in matches if item["ticker"] == state["ticker"]]
    if not exact:
        raise ValueError("未找到该证券代码对应的公司或可用研报，请检查代码。")
    company = exact[0]
    supplied = state.get("company_name", "").strip()
    if supplied and supplied != company["name"]:
        raise ValueError("公司名称与证券代码不一致，请重新确认。")
    return {"ticker": company["ticker"], "company_name": company["name"], "status": "company_confirmed"}


async def collect_reports(state: ResearchState) -> dict:
    reports, diagnostics = await find_reports(state["ticker"], state["as_of"])
    if all(item["status"] == "error" for item in diagnostics[:2]):
        raise RuntimeError("所有已接入的研报源都不可用")
    return {"material_buffer": reports, "source_diagnostics": diagnostics, "status": "materials_collected" if reports else "no_materials"}


async def extract_evidence(state: ResearchState) -> dict:
    attempt = state.get("attempts", {}).get("parse", 0)
    materials = state["material_buffer"][attempt * 3:attempt * 3 + 3]
    parsed = await parse_research_documents.ainvoke({"materials": materials})
    pages = parsed["pages"]
    return {"evidence": pages, "document_errors": [*state.get("document_errors", []), *parsed["failures"]], "status": "evidence_ready" if pages else "no_evidence"}


async def write_chapter(state: ResearchState) -> dict:
    chapter_id = state["chapters"][state["chapter_index"]]
    skill = load_chapter_skill(chapter_id)
    # Earlier outputs are context only: they are not independent evidence.
    previous = [{"title": d["title"], "context": d["text"][:1000]} for d in state.get("chapter_drafts", [])]
    evidence = state["evidence"][:12]
    prompt = ("写一章中文投研初稿，仅使用提供的原文材料，不得将写作指南范例或前文当作事实来源。"
              "每个事实严格使用 [akshare-完整来源ID:p页码] 标注，不要使用 [S1] 等缩写；本引用格式优先于指南中的格式。资料不足时明确标注待核验，禁止编造数据、评级和目标价。"
              "只输出纯文本，使用自然段和数字编号标题，不要使用 Markdown 符号、加粗、表格或代码块。当前不画图，控制在约500字以内。前文仅用于保持一致，如与证据冲突以证据为准并标注。\n"
              f"公司:{state['company_name']} ({state['ticker']}) 截至:{state['as_of']} 深度:{state.get('depth') or '简洁'}\n"
              f"章节:{skill['title']}\n章节方法:{skill['chapter_guidance']}\n溯源规则:{skill['citation_guidance']}\n"
              f"前文摘录:{json.dumps(previous, ensure_ascii=False)}\n资料原文:{json.dumps(evidence, ensure_ascii=False)}")
    text = await generate_text(messages=[{"role": "user", "content": prompt}], max_tokens=4096)
    valid = {(e["sourceId"], str(e["page"])) for e in evidence}
    refs = re.findall(r"\[(akshare-[a-f0-9]+):p(\d+)\]", text)
    invalid = [f"{source}:p{page}" for source, page in refs if (source, page) not in valid]
    invalid.extend(re.findall(r"\[(S\d+(?::p\d+)?)\]", text, flags=re.I))
    if not refs:
        invalid.append("未识别到有效格式的来源引用")
    draft = {"id": chapter_id, "title": skill["title"], "text": text,
             "status": "needs-review", "invalid_references": invalid}
    next_index = state["chapter_index"] + 1
    return {"chapter_drafts": [*state.get("chapter_drafts", []), draft], "chapter_index": next_index,
            "status": "draft_complete" if next_index == len(state["chapters"]) else "drafting"}


async def execute_step(state: ResearchState) -> dict:
    action = state["next_action"]
    name, stage, func = {
        "resolve_company": ("company", "company", resolve_company), "retry_company": ("company", "company", resolve_company),
        "collect_reports": ("reports", "reports", collect_reports), "retry_reports": ("reports", "reports", collect_reports),
        "parse_documents": ("parse", "parse", extract_evidence), "retry_parse": ("parse", "parse", extract_evidence),
        "write_chapter": ("write", "write", write_chapter),
    }[action]
    attempts = dict(state.get("attempts", {}))
    attempts[name] = attempts.get(name, 0) + 1
    try:
        update = await func(state)
        if name == "parse" and not update.get("evidence") and len(state.get("material_buffer", [])) > attempts[name] * 3 and attempts[name] < 2:
            return {**update, "stage": stage, "attempts": attempts, "last_error": "当前批次未能读取正文，可尝试下一批候选研报。"}
        # A supplied name mismatch is a user input error, not a retryable failure.
        return {**update, "stage": stage, "attempts": attempts, "last_error": None}
    except ValueError as exc:
        return {"stage": "invalid_input", "attempts": attempts, "last_error": str(exc), "status": "error"}
    except Exception:
        return {"stage": stage, "attempts": attempts, "last_error": f"{stage} 阶段执行失败，请检查服务或稍后重试。", "status": "error"}


def route(state: ResearchState) -> str:
    return END if state["next_action"] in ("stop", "finish") else "execute"


builder = StateGraph(ResearchState)
builder.add_node("supervisor", supervise)
builder.add_node("execute", execute_step)
builder.add_edge(START, "supervisor")
builder.add_conditional_edges("supervisor", route)
builder.add_edge("execute", "supervisor")
research_graph = builder.compile()


def initial_state(ticker: str, company_name: str = "", depth: str | None = None, generate_draft: bool = False, chapters: list[str] | None = None) -> ResearchState:
    chosen = chapters if chapters is not None else [c.id for c in CHAPTERS]
    if len(chosen) != len(set(chosen)) or any(c not in {x.id for x in CHAPTERS} for c in chosen):
        raise ValueError("章节 ID 无效或重复")
    return {"ticker": ticker.strip(), "company_name": company_name.strip(), "depth": depth,
            "as_of": datetime.now(timezone(timedelta(hours=8))).date().isoformat(),
            "chapters": chosen if generate_draft else [], "material_buffer": [], "status": "started",
            "generate_draft": generate_draft, "chapter_drafts": [], "chapter_index": 0,
            "stage": "start", "attempts": {}, "last_error": None, "supervisor_events": []}
