"""Minimal per-request graph: resolve ticker, fetch reports, collect materials."""
import asyncio
import json
import os
import re
import httpx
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
from tools.financials import search_financial_statements
from tools.web_search import web_search
from tools.choice import choice_financial_metrics
import sec_provider


class ResearchState(TypedDict, total=False):
    ticker: str
    market: str
    company: dict[str, Any]
    company_name: str
    depth: str | None
    skill_version: str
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
    buffer: dict[str, Any]
    data_quality: dict[str, Any]


async def resolve_company(state: ResearchState) -> dict:
    if re.fullmatch(r"[A-Z]{1,5}(?:[.-][A-Z])?", state["ticker"]):
        company = await asyncio.to_thread(sec_provider.resolve_us, state["ticker"])
        if not company:
            raise ValueError("未找到该美股代码对应的 SEC 公司。")
        if state.get("company_name") and state["company_name"].casefold() != company["name"].casefold():
            raise ValueError("公司名称与证券代码不一致，请重新确认。")
        return {"ticker": company["ticker"], "company_name": company["name"], "company": company, "market": "US", "status": "company_confirmed"}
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
    if state.get("market") == "US":
        filings = await sec_provider.filings(state["company"], state["as_of"])
        return {"material_buffer": filings, "buffer": {**state.get("buffer", {}), "reports": filings},
                "source_diagnostics": [{"source": "SEC EDGAR", "status": "ok" if filings else "empty", "count": len(filings), "message": "公司法定披露文件，不是券商研报"}],
                "status": "materials_collected" if filings else "no_materials"}
    reports, diagnostics = await find_reports(state["ticker"], state["as_of"])
    if all(item["status"] == "error" for item in diagnostics[:2]):
        raise RuntimeError("所有已接入的研报源都不可用")
    return {"material_buffer": reports, "buffer": {**state.get("buffer", {}), "reports": reports}, "source_diagnostics": diagnostics, "status": "materials_collected" if reports else "no_materials"}


async def collect_financials(state: ResearchState) -> dict:
    async def collect_choice(financials: dict) -> dict:
        if state.get("market") == "US":
            return {"status": "unsupported", "message": "当前 Choice 接入仅覆盖 A 股的两项指标", "records": []}
        records = financials.get("statements", {}).get("income_statement", {}).get("records", [])
        report_date = str(records[0].get("REPORT_DATE", ""))[:10] if records else ""
        if not report_date:
            return {"status": "unavailable", "message": "缺少可确认的财报期，未请求 Choice 指标", "records": []}
        return await choice_financial_metrics.ainvoke({"ticker": state["ticker"], "report_date": report_date})

    financial_job = sec_provider.financials(state["company"], state["as_of"]) if state.get("market") == "US" else search_financial_statements.ainvoke({"ticker": state["ticker"], "as_of": state["as_of"]})
    if os.getenv("RESEARCH_WEB_SEARCH", "0") != "1":
        financials = await financial_job
        choice = await collect_choice(financials)
        diagnostics = [{**d, "status": choice["status"], "count": len(choice.get("records", [])), "message": choice["message"]} if d.get("source") == "Choice" else d for d in state.get("source_diagnostics", [])]
        return {"buffer": {**state.get("buffer", {}), "financial_statements": financials, "choice_financials": choice,
                           "web_search": {"status": "disabled", "message": "网页搜索默认关闭，优先使用结构化数据源。"}}, "source_diagnostics": diagnostics}
    financials, domestic, international = await asyncio.gather(
        financial_job,
        web_search.ainvoke({"query": f"{state['company_name']} {state['ticker']} 研报", "limit": 5}),
        web_search.ainvoke({"query": f"{state['company_name']} {state['ticker']} equity research report", "limit": 5}))
    if state.get("market") != "US" and domestic["status"] != "ok":
        # Known Eastmoney records are genuine catalog leads, not claimed search-engine results.
        leads = [{"title": m["source"]["title"], "url": m["source"]["url"], "snippet": "东方财富研报目录，正文待核验"} for m in state.get("material_buffer", []) if m["source"].get("url")]
        if leads:
            domestic = {"provider": "东方财富研报目录（搜索回退）", "status": "ok", "results": leads[:5], "message": f"网页搜索未返回有效链接，回退至东方财富目录：{min(len(leads), 5)} 条"}
    search = {"status": "ok" if any(x["status"] == "ok" for x in (domestic, international)) else "unavailable",
              "message": "中英文公开网页检索，结果为待核验线索", "domestic": domestic, "international": international}
    choice = await collect_choice(financials)
    diagnostics = [{**d, "status": choice["status"], "count": len(choice.get("records", [])), "message": choice["message"]} if d.get("source") == "Choice" else d for d in state.get("source_diagnostics", [])]
    return {"buffer": {**state.get("buffer", {}), "financial_statements": financials, "choice_financials": choice, "web_search": search}, "source_diagnostics": diagnostics}


async def check_data(state: ResearchState) -> dict:
    statements = state.get("buffer", {}).get("financial_statements", {}).get("statements", {})
    missing = [name for name in ("balance_sheet", "income_statement", "cash_flow") if statements.get(name, {}).get("status") != "ok"]
    periods = {name: str(value["records"][0].get("REPORT_DATE") or value["records"][0].get("end") or "")[:10] for name, value in statements.items() if value.get("records")}
    currencies = {name: value["records"][0].get("CURRENCY") or value["records"][0].get("unit") for name, value in statements.items() if value.get("records")}
    warnings = []
    choice = state.get("buffer", {}).get("choice_financials", {})
    east_rows = statements.get("income_statement", {}).get("records", [])
    if choice.get("status") == "ok" and east_rows and choice.get("report_date") == str(east_rows[0].get("REPORT_DATE", ""))[:10]:
        for item in choice.get("records", []):
            field = {"INCOMESTATEMENT_9": "OPERATE_INCOME", "INCOMESTATEMENT_61": "PARENT_NETPROFIT"}.get(item.get("indicator"))
            east = east_rows[0].get(field) if field else None
            value = item.get("value")
            if isinstance(east, (int, float)) and isinstance(value, (int, float)) and abs(east - value) > max(1, abs(east) * 0.000001):
                warnings.append(f"Choice 与东方财富的 {field} 数值不一致，请核对口径及修订。")
    if len(set(periods.values())) > 1: warnings.append("三表最新报告期不一致，需对齐后比较。")
    known_currencies = {c for c in currencies.values() if c}
    if len(known_currencies) > 1: warnings.append("三表币种不一致。")
    return {"data_quality": {"status": "partial" if missing or not state.get("material_buffer") else "ready_for_review",
                             "missing_statements": missing, "report_count": len(state.get("material_buffer", [])),
                             "latest_periods": periods, "currencies": currencies, "warnings": warnings,
                             "note": "仅检查数据是否返回；SEC 返回的是部分 XBRL 科目，并非完整三表。财务与研报数值一致性尚未核验。" if state.get("market") == "US" else "仅检查数据是否返回；财务与研报数值一致性尚未核验。"}}


async def extract_evidence(state: ResearchState) -> dict:
    attempt = state.get("attempts", {}).get("parse", 0)
    materials = state["material_buffer"][attempt * 3:attempt * 3 + 3]
    parsed = await parse_research_documents.ainvoke({"materials": materials})
    pages = parsed["pages"]
    return {"evidence": pages, "document_errors": [*state.get("document_errors", []), *parsed["failures"]], "status": "evidence_ready" if pages else "no_evidence"}


async def write_chapter(state: ResearchState) -> dict:
    chapter_id = state["chapters"][state["chapter_index"]]
    skill = load_chapter_skill(chapter_id, state.get("skill_version", "1.0"))
    # Earlier outputs are context only: they are not independent evidence.
    previous = [{"title": d["title"], "context": d["text"][:1000]} for d in state.get("chapter_drafts", [])]
    evidence = state["evidence"][:12]
    prompt = ("写一章中文投研初稿，仅使用提供的原文材料，不得将写作指南范例或前文当作事实来源。"
              "每个事实严格使用 [来源ID:p位置编号] 标注，来源ID和位置编号必须与资料原文一致，不要使用 [S1] 等缩写；SEC HTML 的位置是片段编号而非纸质页码。资料不足时明确标注待核验，禁止编造数据、评级和目标价。"
              "只输出纯文本，使用自然段和数字编号标题，不要使用 Markdown 符号、加粗、表格或代码块。当前不画图，控制在约500字以内。前文仅用于保持一致，如与证据冲突以证据为准并标注。\n"
              f"公司:{state['company_name']} ({state['ticker']}) 截至:{state['as_of']} 深度:{state.get('depth') or '简洁'}\n"
              f"Skill版本:{skill['version']}\n总编排指南:{skill.get('orchestration_guidance', '')}\n全局口径指南:{skill.get('global_guidance', '')}\n"
              f"章节:{skill['title']}\n章节方法:{skill['chapter_guidance']}\n溯源规则:{skill['citation_guidance']}\n"
              f"前文摘录:{json.dumps(previous, ensure_ascii=False)}\n资料原文:{json.dumps(evidence, ensure_ascii=False)}")
    text = await generate_text(messages=[{"role": "user", "content": prompt}], max_tokens=4096)
    valid = {(e["sourceId"], str(e["page"])) for e in evidence}
    refs = re.findall(r"\[((?:akshare|sec)-[a-zA-Z0-9]+):p(\d+)\]", text)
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
        "collect_financials": ("financials", "financials", collect_financials),
        "check_data": ("quality", "quality", check_data),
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
    except FileNotFoundError:
        return {"stage": stage, "attempts": attempts, "last_error": f"未找到 Skill {state.get('skill_version', '1.0')} 文件，请检查版本目录配置。", "status": "error"}
    except httpx.HTTPStatusError as exc:
        if state.get("ticker", "").isalpha() and exc.response.status_code == 403:
            return {"stage": stage, "attempts": attempts, "last_error": "SEC 拒绝访问（HTTP 403）；请检查 SEC_USER_AGENT 联系信息和网络访问限制。", "status": "error"}
        return {"stage": stage, "attempts": attempts, "last_error": f"{stage} 数据源返回 HTTP {exc.response.status_code}。", "status": "error"}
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


def initial_state(ticker: str, company_name: str = "", depth: str | None = None, generate_draft: bool = False, chapters: list[str] | None = None, skill_version: str = "1.0") -> ResearchState:
    if skill_version not in ("1.0", "2.0"):
        raise ValueError("不支持的 Skill 版本")
    chosen = chapters if chapters is not None else [c.id for c in CHAPTERS]
    if len(chosen) != len(set(chosen)) or any(c not in {x.id for x in CHAPTERS} for c in chosen):
        raise ValueError("章节 ID 无效或重复")
    return {"ticker": ticker.strip().upper(), "company_name": company_name.strip(), "depth": depth, "skill_version": skill_version,
            "as_of": datetime.now(timezone(timedelta(hours=8))).date().isoformat(),
            "chapters": chosen if generate_draft else [], "material_buffer": [], "status": "started",
            "generate_draft": generate_draft, "chapter_drafts": [], "chapter_index": 0,
            "stage": "start", "attempts": {}, "last_error": None, "supervisor_events": [], "buffer": {"reports": [], "financial_statements": {}, "web_search": {}}, "data_quality": {}}
