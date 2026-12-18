"""Per-request research graph: acquire, index, write parallel chapters and review dates."""

import asyncio
import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, TypedDict

import httpx
import requests
from citations import normalize_citations
from company_agent import emit, run_chapter_agent
from evidence_buffer import partition_evidence, select_chapter
from financial_evidence import financial_evidence
from langgraph.graph import END, START, StateGraph
from llm import generate_text
from providers import cninfo, sec_provider
from providers.akshare_provider import search_companies
from providers.report_sources import find_reports
from research_rag import build_index, retrieve
from skill24_compliance import scaffold
from supervisor import supervise
from temporal import context, eligible_evidence, temporal_validation, validate_time
from tools.choice import choice_financial_metrics
from tools.document_parser import parse_research_documents
from tools.domestic_search import domestic_research_search
from tools.financials import search_financial_statements
from tools.lead_validator import validate_leads
from tools.web_search import web_search

from skills import CHAPTERS, load_chapter_skill


class ResearchState(TypedDict, total=False):
    temporal_issues: dict
    temporal_context: dict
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
    thesis_result: dict
    financials_result: dict
    chapter_index: int
    stage: str
    attempts: dict[str, int]
    last_error: str | None
    next_action: str
    supervisor_events: list[dict[str, str]]
    source_diagnostics: list[dict[str, Any]]
    buffer: dict[str, Any]
    data_quality: dict[str, Any]
    retrieval_index: dict[str, Any]
    skill24_ledger: dict[str, Any]


async def resolve_company(state: ResearchState) -> dict:
    if re.fullmatch(r"[A-Z]{1,5}(?:[.-][A-Z])?", state["ticker"]):
        company = await asyncio.to_thread(sec_provider.resolve_us, state["ticker"])
        if not company:
            raise ValueError("未找到该美股代码对应的 SEC 公司。")
        if (
            state.get("company_name")
            and state["company_name"].casefold() != company["name"].casefold()
        ):
            raise ValueError("公司名称与证券代码不一致，请重新确认。")
        return {
            "ticker": company["ticker"],
            "company_name": company["name"],
            "company": company,
            "market": "US",
            "status": "company_confirmed",
        }
    matches = await asyncio.to_thread(search_companies, state["ticker"])
    exact = [item for item in matches if item["ticker"] == state["ticker"]]
    if not exact:
        raise ValueError("未找到该证券代码对应的公司或可用研报，请检查代码。")
    company = exact[0]
    supplied = state.get("company_name", "").strip()
    if supplied and supplied != company["name"]:
        raise ValueError("公司名称与证券代码不一致，请重新确认。")
    return {
        "ticker": company["ticker"],
        "company_name": company["name"],
        "status": "company_confirmed",
    }


async def collect_reports(state: ResearchState) -> dict:
    if state.get("market") == "US":
        filings = await sec_provider.filings(state["company"], state["as_of"])
        return {
            "material_buffer": filings,
            "buffer": {**state.get("buffer", {}), "reports": filings},
            "source_diagnostics": [
                {
                    "source": "SEC EDGAR",
                    "status": "ok" if filings else "empty",
                    "count": len(filings),
                    "message": "公司法定披露文件，不是券商研报",
                }
            ],
            "status": "materials_collected" if filings else "no_materials",
        }
    reports_job, filing_job = await asyncio.gather(
        find_reports(state["ticker"], state["as_of"]),
        cninfo.filings(state["ticker"], state["as_of"]),
        return_exceptions=True,
    )
    if isinstance(reports_job, Exception):
        reports, diagnostics = (
            [],
            [dict(source="研报目录", status="error", count=0, message="研报查询失败")],
        )
    else:
        reports, diagnostics = reports_job
    if isinstance(filing_job, Exception):
        filings, diagnostic = (
            [],
            dict(source="巨潮资讯", status="error", count=0, message="披露查询失败"),
        )
    else:
        filings, diagnostic = filing_job
    # First batch: latest annual, interim and material event. Preserve broker priority thereafter.
    materials = filings[:3] + reports + filings[3:]
    buffer = {**state.get("buffer", {}), "reports": reports, "filings": filings}
    return dict(
        material_buffer=materials,
        buffer=buffer,
        source_diagnostics=[*diagnostics, diagnostic],
        status="materials_collected" if materials else "no_materials",
    )


async def collect_financials(state: ResearchState) -> dict:
    async def collect_choice(financials: dict) -> dict:
        if state.get("market") == "US":
            return {
                "status": "unsupported",
                "message": "当前 Choice 接入仅覆盖 A 股的两项指标",
                "records": [],
            }
        records = financials.get("statements", {}).get("income_statement", {}).get("records", [])
        report_date = str(records[0].get("REPORT_DATE", ""))[:10] if records else ""
        if not report_date:
            return {
                "status": "unavailable",
                "message": "缺少可确认的财报期，未请求 Choice 指标",
                "records": [],
            }
        return await choice_financial_metrics.ainvoke(
            {"ticker": state["ticker"], "report_date": report_date}
        )

    financial_job = (
        sec_provider.financials(state["company"], state["as_of"])
        if state.get("market") == "US"
        else search_financial_statements.ainvoke(
            {"ticker": state["ticker"], "as_of": state["as_of"]}
        )
    )
    if os.getenv("RESEARCH_WEB_SEARCH", "0") != "1":
        financials = await financial_job
        choice = await collect_choice(financials)
        diagnostics = [
            {
                **d,
                "status": choice["status"],
                "count": len(choice.get("records", [])),
                "message": choice["message"],
            }
            if d.get("source") == "Choice"
            else d
            for d in state.get("source_diagnostics", [])
        ]
        return {
            "buffer": {
                **state.get("buffer", {}),
                "financial_statements": financials,
                "choice_financials": choice,
                "web_search": {
                    "status": "disabled",
                    "message": "网页搜索默认关闭，优先使用结构化数据源。",
                },
            },
            "source_diagnostics": diagnostics,
        }
    financials, domestic, international = await asyncio.gather(
        financial_job,
        web_search.ainvoke(
            {"query": f"{state['company_name']} {state['ticker']} 研报", "limit": 5}
        ),
        web_search.ainvoke(
            {
                "query": f"{state['company_name']} {state['ticker']} equity research report",
                "limit": 5,
            }
        ),
    )
    if state.get("market") != "US" and domestic["status"] != "ok":
        # Known Eastmoney records are genuine catalog leads, not claimed search-engine results.
        leads = [
            {
                "title": m["source"]["title"],
                "url": m["source"]["url"],
                "snippet": "东方财富研报目录，正文待核验",
            }
            for m in state.get("buffer", {}).get("reports", state.get("material_buffer", []))
            if m.get("source", {}).get("url") and not m["source"].get("filing_type")
        ]
        if leads:
            domestic = {
                "provider": "东方财富研报目录（搜索回退）",
                "status": "ok",
                "results": leads[:5],
                "message": f"网页搜索未返回有效链接，回退至东方财富目录：{min(len(leads), 5)} 条",
            }
    search = {
        "status": "ok"
        if any(x["status"] == "ok" for x in (domestic, international))
        else "unavailable",
        "message": "中英文公开网页检索，结果为待核验线索",
        "domestic": domestic,
        "international": international,
    }
    choice = await collect_choice(financials)
    diagnostics = [
        {
            **d,
            "status": choice["status"],
            "count": len(choice.get("records", [])),
            "message": choice["message"],
        }
        if d.get("source") == "Choice"
        else d
        for d in state.get("source_diagnostics", [])
    ]
    return {
        "buffer": {
            **state.get("buffer", {}),
            "financial_statements": financials,
            "choice_financials": choice,
            "web_search": search,
        },
        "source_diagnostics": diagnostics,
    }


async def check_data(state: ResearchState) -> dict:
    statements = state.get("buffer", {}).get("financial_statements", {}).get("statements", {})
    missing = [
        name
        for name in ("balance_sheet", "income_statement", "cash_flow")
        if statements.get(name, {}).get("status") != "ok"
    ]
    periods = {
        name: str(value["records"][0].get("REPORT_DATE") or value["records"][0].get("end") or "")[
            :10
        ]
        for name, value in statements.items()
        if value.get("records")
    }
    currencies = {
        name: value["records"][0].get("CURRENCY") or value["records"][0].get("unit")
        for name, value in statements.items()
        if value.get("records")
    }
    warnings = []
    choice = state.get("buffer", {}).get("choice_financials", {})
    east_rows = statements.get("income_statement", {}).get("records", [])
    if (
        choice.get("status") == "ok"
        and east_rows
        and choice.get("report_date") == str(east_rows[0].get("REPORT_DATE", ""))[:10]
    ):
        for item in choice.get("records", []):
            field = {
                "INCOMESTATEMENT_9": "OPERATE_INCOME",
                "INCOMESTATEMENT_61": "PARENT_NETPROFIT",
            }.get(item.get("indicator"))
            east = east_rows[0].get(field) if field else None
            value = item.get("value")
            if (
                isinstance(east, (int, float))
                and isinstance(value, (int, float))
                and abs(east - value) > max(1, abs(east) * 0.000001)
            ):
                warnings.append(f"Choice 与东方财富的 {field} 数值不一致，请核对口径及修订。")
    if len(set(periods.values())) > 1:
        warnings.append("三表最新报告期不一致，需对齐后比较。")
    known_currencies = {c for c in currencies.values() if c}
    if len(known_currencies) > 1:
        warnings.append("三表币种不一致。")
    return {
        "data_quality": {
            "status": "partial"
            if missing or not state.get("material_buffer")
            else "ready_for_review",
            "missing_statements": missing,
            "report_count": sum(
                m.get("source", {}).get("kind") == "research-report"
                for m in state.get("material_buffer", [])
            ),
            "latest_periods": periods,
            "currencies": currencies,
            "warnings": warnings,
            "note": "仅检查数据是否返回；SEC 返回的是部分 XBRL 科目，并非完整三表。财务与研报数值一致性尚未核验。"
            if state.get("market") == "US"
            else "仅检查数据是否返回；财务与研报数值一致性尚未核验。",
        }
    }


async def supplement_search(state: ResearchState) -> dict:
    """Collect bounded Chinese/English leads; do not treat snippets as verified reports."""
    domestic, targeted, international = await asyncio.gather(
        domestic_research_search.ainvoke(
            {"query": f"{state['company_name']} {state['ticker']} 券商 研报", "limit": 5}
        ),
        domestic_research_search.ainvoke(
            {
                "query": f"{state['company_name']} {state['ticker']} 研报 新浪财经 研究报告",
                "limit": 10,
            }
        ),
        web_search.ainvoke(
            {
                "query": f"{state['company_name']} {state['ticker']} equity research report",
                "limit": 5,
            }
        ),
    )
    leads = domestic.get("results", []) + targeted.get("results", [])
    accepted, rejected = await validate_leads(
        leads,
        state["ticker"],
        state.get("as_of") or datetime.now(timezone(timedelta(hours=8))).date().isoformat(),
        state.get("material_buffer", []),
    )
    search = {
        "status": "ok"
        if any(x["status"] == "ok" for x in (domestic, international))
        else "unavailable",
        "message": "搜索结果经来源、标的、时间及正文初筛，未通过者不进入候选池。",
        "domestic": domestic,
        "targeted": targeted,
        "international": international,
        "validation": {"accepted": len(accepted), "rejected": rejected},
    }
    return {
        "material_buffer": [*state.get("material_buffer", []), *accepted],
        "buffer": {**state.get("buffer", {}), "web_search": search},
    }


async def extract_evidence(state: ResearchState) -> dict:
    attempted = {e.get("sourceId") for e in state.get("evidence", [])} | {
        e.get("sourceId") for e in state.get("document_errors", [])
    }
    materials = [
        m for m in state["material_buffer"] if m.get("source", {}).get("sourceId") not in attempted
    ][:3]
    parsed = await parse_research_documents.ainvoke({"materials": materials})
    source_metadata = {m["source"].get("sourceId"): m["source"] for m in materials}
    pages = [
        {
            **page,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            **{
                key: source_metadata.get(page.get("sourceId"), {}).get(key)
                for key in ("publisher", "published", "ticker", "report_period", "filing_type")
            },
        }
        for page in parsed["pages"]
    ]
    all_evidence = [*state.get("evidence", []), *pages]
    return {
        "evidence": all_evidence,
        "buffer": {
            **state.get("buffer", {}),
            "research_partitions": partition_evidence(all_evidence),
        },
        "document_errors": [*state.get("document_errors", []), *parsed["failures"]],
        "status": "evidence_ready" if pages else "no_evidence",
    }


async def write_chapter(state: ResearchState) -> dict:
    chapter_id = state["chapters"][state["chapter_index"]]
    skill = load_chapter_skill(chapter_id, state.get("skill_version", "1.0"))
    if chapter_id != "conclusion":
        draft = await research_part(state, chapter_id)
        next_index = state["chapter_index"] + 1
        drafts = [*state.get("chapter_drafts", []), draft]
        incomplete = has_gaps(drafts)
        update = {
            "chapter_drafts": drafts,
            "chapter_index": next_index,
            "status": ("draft_incomplete" if incomplete else "draft_complete")
            if next_index == len(state["chapters"])
            else "drafting",
        }
        delta = draft.pop("_delta", {})
        if delta.get("pages") or delta.get("failures"):
            materials = {m["source"]["sourceId"]: m for m in state.get("material_buffer", [])}
            for m in delta["materials"]:
                materials.setdefault(m["source"]["sourceId"], m)
            pages = [*state.get("evidence", []), *delta["pages"]]
            buffer = dict(
                state.get("buffer", {}),
                research_partitions=partition_evidence(pages),
                reports=[
                    m for m in materials.values() if m["source"].get("kind") == "research-report"
                ],
            )
            if delta.get("financial_statements"):
                buffer["financial_statements"] = delta["financial_statements"]
            update.update(
                temporal_context=context(pages, state["as_of"]),
                material_buffer=list(materials.values()),
                evidence=pages,
                buffer=buffer,
                document_errors=[*state.get("document_errors", []), *delta["failures"]],
            )
            update.update(await check_data({**state, **update}))
            if delta["pages"] and state.get("retrieval_index", {}).get("status") == "ready":
                update["retrieval_index"] = await build_index(
                    state["ticker"], buffer["research_partitions"]
                )
        if state.get("skill_version") == "2.4":
            registry, sources = scaffold(
                state["ticker"],
                state.get("company_name", ""),
                state["as_of"],
                update.get("material_buffer", state.get("material_buffer", [])),
                drafts,
                update.get("evidence", state.get("evidence", [])),
            )
            ledger = state.get("skill24_ledger", {})
            update["skill24_ledger"] = {
                **ledger,
                "registry": ledger.get("registry", registry),
                "sources": sources,
                "status": "incomplete",
            }
        return update
    # Earlier outputs are context only: they are not independent evidence.
    previous = [
        {"title": d["title"], "context": d["text"][:1000]} for d in state.get("chapter_drafts", [])
    ]
    partitioned = state.get("buffer", {}).get("research_partitions") or partition_evidence(
        state["evidence"]
    )
    evidence = (
        await retrieve(state["retrieval_index"], partitioned, chapter_id)
        if state.get("retrieval_index")
        else select_chapter(partitioned, chapter_id)
    )
    if chapter_id == "financials":
        financial_rows = [
            item
            for item in state.get("evidence", [])
            if item.get("location_type") == "financial_record"
        ]
        existing = {(item.get("sourceId"), item.get("page")) for item in financial_rows}
        evidence = [
            *financial_rows,
            *(
                item
                for item in evidence
                if (item.get("sourceId"), item.get("page")) not in existing
            ),
        ]
    if not evidence:
        draft = {
            "id": chapter_id,
            "title": skill["title"],
            "text": "该章节暂无匹配的可引用材料，待补充与核验。",
            "status": "needs-review",
            "invalid_references": ["章节缺少匹配材料"],
        }
        next_index = state["chapter_index"] + 1
        drafts = [*state.get("chapter_drafts", []), draft]
        return {
            "chapter_drafts": drafts,
            "chapter_index": next_index,
            "status": ("draft_incomplete" if has_gaps(drafts) else "draft_complete")
            if next_index == len(state["chapters"])
            else "drafting",
        }
    format_rules = (
        "只输出纯文本和自然段，不要输出 Markdown。严格遵循所选 Skill 的章节任务、口径与风险规则；每段不超过250字。"
        "图表由导出程序另行生成，缺失的模型、数字、预测、来源一律标明缺口，禁止宣称模型已建立、勾稽或门禁已通过。"
        if state.get("skill_version") == "2.4"
        else "只输出纯文本，使用自然段和数字编号标题，不要使用 Markdown 符号、加粗、表格或代码块。当前不画图，控制在约500字以内。"
    )
    prompt = (
        "写一章中文投研初稿，仅使用提供的原文材料，不得将写作指南范例或前文当作事实来源。"
        "每个事实严格使用 [来源ID:p位置编号] 标注，来源ID和位置编号必须与资料原文一致，不要使用 [S1] 等缩写；SEC HTML 的位置是片段编号而非纸质页码。资料不足时明确标注待核验，禁止编造数据、评级和目标价。"
        f"{format_rules}前文仅用于保持一致，如与证据冲突以证据为准并标注。\n"
        "fin- 开头的来源为东方财富接口原始财务记录，并非已经逐项核实的公司公告；按记录中的币种、单位和报告期准确引用，不得把报表累计值当单季度值，不得声称三表模型或勾稽已完成。\n"
        f"公司:{state['company_name']} ({state['ticker']}) 截至:{state['as_of']} 深度:{state.get('depth') or '简洁'}\n"
        f"Skill版本:{skill['version']}\n总编排指南:{skill.get('orchestration_guidance', '')}\n全局口径指南:{skill.get('global_guidance', '')}\n"
        f"台账状态:{json.dumps(state.get('skill24_ledger', {}), ensure_ascii=False)}\n"
        f"章节:{skill['title']}\n章节方法:{skill['chapter_guidance']}\n溯源规则:{skill['citation_guidance']}\n"
        f"前文摘录:{json.dumps(previous, ensure_ascii=False)}\n资料原文:{json.dumps(evidence, ensure_ascii=False)}"
    )
    prompt += "\n时间基准（不得混用预测与实绩，标明期间）" + json.dumps(
        state.get("temporal_context", {}), ensure_ascii=False
    )
    text = await generate_text(
        messages=[{"role": "user", "content": prompt}],
        max_tokens=8192 if state.get("skill_version") == "2.4" else 4096,
    )
    text, invalid = normalize_citations(text, evidence)
    invalid.extend(validate_time(text, evidence, state["evidence"], state["as_of"]))
    draft = {
        "id": chapter_id,
        "title": skill["title"],
        "text": text,
        "status": "needs-review",
        "invalid_references": invalid,
    }
    next_index = state["chapter_index"] + 1
    drafts = [*state.get("chapter_drafts", []), draft]
    update = {
        "chapter_drafts": drafts,
        "chapter_index": next_index,
        "status": ("draft_incomplete" if has_gaps(drafts) else "draft_complete")
        if next_index == len(state["chapters"])
        else "drafting",
    }
    if state.get("skill_version") == "2.4":
        registry, sources = scaffold(
            state["ticker"],
            state.get("company_name", ""),
            state["as_of"],
            state.get("material_buffer", []),
            drafts,
            state.get("evidence", []),
        )
        ledger = state.get("skill24_ledger", {})
        update["skill24_ledger"] = {
            **ledger,
            "registry": ledger.get("registry", registry),
            "sources": sources,
            "status": "incomplete",
            "note": "来源条目为骨架，逐句引文、模型与门禁仍须验证。",
        }
    return update


def build_temporal_context(state: ResearchState) -> dict:
    rows = state.get("buffer", {}).get("financial_statements", {})
    sources, pages = financial_evidence(state["ticker"], rows)
    usable = eligible_evidence(dict(state, evidence=pages, material_buffer=sources))
    return {"temporal_context": context(usable, state["as_of"])}


async def index_materials(state: ResearchState) -> dict:
    financial_sources, financial_pages = financial_evidence(
        state["ticker"], state.get("buffer", {}).get("financial_statements", {})
    )
    evidence = [*state.get("evidence", []), *financial_pages]
    materials = [*state.get("material_buffer", []), *financial_sources]
    evidence = eligible_evidence(dict(state, evidence=evidence, material_buffer=materials))
    buffer = {**state["buffer"], "research_partitions": partition_evidence(evidence)}
    # The company researcher searches the source pages directly and does not
    # consume the vector index. Avoid a needless embeddings service dependency.
    if state.get("chapters") == ["company"]:
        index = {"status": "skipped", "reason": "company_agent_searches_source_pages"}
    else:
        index = await build_index(state["ticker"], buffer["research_partitions"])
    status = (
        "retrieval_skipped"
        if index["status"] == "skipped"
        else ("retrieval_ready" if index["status"] == "ready" else "retrieval_partial")
    )
    update = {
        "temporal_context": context(evidence, state["as_of"]),
        "retrieval_index": index,
        "evidence": evidence,
        "material_buffer": materials,
        "buffer": buffer,
        "status": status,
    }
    if state.get("skill_version") == "2.4":
        registry, sources = scaffold(
            state["ticker"], state.get("company_name", ""), state["as_of"], materials
        )
        update["skill24_ledger"] = {
            "registry": registry,
            "sources": sources,
            "shortcut": {
                "status": "suspended",
                "message": "用户要求暂时封存 Shortcut，未自动登录或运行",
            },
            "status": "incomplete",
            "note": "已建立空台账骨架；尚未核实逐句来源和三表模型，不可视为通过门禁。",
        }
    return update


async def execute_step(state: ResearchState) -> dict:
    action = state["next_action"]
    name, stage, func = {
        "resolve_company": ("company", "company", resolve_company),
        "retry_company": ("company", "company", resolve_company),
        "collect_reports": ("reports", "reports", collect_reports),
        "retry_reports": ("reports", "reports", collect_reports),
        "collect_financials": ("financials", "financials", collect_financials),
        "check_data": ("quality", "quality", check_data),
        "supplement_search": ("supplement", "supplement", supplement_search),
        "parse_documents": ("parse", "parse", extract_evidence),
        "retry_parse": ("parse", "parse", extract_evidence),
        "index_materials": ("index", "index", index_materials),
        "write_chapter": ("write", "write", write_chapter),
    }[action]
    attempts = dict(state.get("attempts", {}))
    attempts[name] = attempts.get(name, 0) + 1
    try:
        update = await func(state)
        if stage == "financials":
            update.update(build_temporal_context({**state, **update}))
        # A supplied name mismatch is a user input error, not a retryable failure.
        return {**update, "stage": stage, "attempts": attempts, "last_error": None}
    except ValueError as exc:
        return {
            "stage": "invalid_input",
            "attempts": attempts,
            "last_error": str(exc),
            "status": "error",
        }
    except FileNotFoundError:
        return {
            "stage": stage,
            "attempts": attempts,
            "last_error": f"未找到 Skill {state.get('skill_version', '1.0')} 文件，请检查版本目录配置。",
            "status": "error",
        }
    except httpx.HTTPStatusError as exc:
        if state.get("ticker", "").isalpha() and exc.response.status_code == 403:
            return {
                "stage": stage,
                "attempts": attempts,
                "last_error": "SEC 拒绝访问（HTTP 403）；请检查 SEC_USER_AGENT 联系信息和网络访问限制。",
                "status": "error",
            }
        return {
            "stage": stage,
            "attempts": attempts,
            "last_error": f"{stage} 数据源返回 HTTP {exc.response.status_code}。",
            "status": "error",
        }
    except (requests.exceptions.ConnectionError, httpx.ConnectError, httpx.TimeoutException):
        return {
            "stage": stage,
            "attempts": attempts,
            "last_error": f"{stage} 阶段无法连接数据或模型服务，请检查网络、DNS 和服务状态。",
            "status": "error",
        }
    except Exception:
        return {
            "stage": stage,
            "attempts": attempts,
            "last_error": f"{stage} 阶段执行失败，请检查服务或稍后重试。",
            "status": "error",
        }


def has_gaps(drafts):
    return any(
        d.get("invalid_references")
        or d.get("research_review", {}).get("status") not in (None, "automatic_checks_passed")
        for d in drafts
    )


async def research_part(state, key, prior=None):
    try:
        skill = load_chapter_skill(key, state.get("skill_version", "1.0"))
        local = dict(state)
        if prior:
            local.update(resume_review=prior["research_review"], resume_text=prior["text"])
        if key != "company" and state.get("retrieval_index", {}).get("status") == "ready":
            ranked = await retrieve(
                state["retrieval_index"], state["buffer"]["research_partitions"], key
            )
            keys = {(e["sourceId"], e["page"]) for e in ranked}
            local["evidence"] = sorted(
                state["evidence"], key=lambda e: (e["sourceId"], e["page"]) not in keys
            )
        return await run_chapter_agent(local, skill, key)
    except Exception as exc:
        import logging

        logging.getLogger(__name__).exception("研究章节失败 %s", key)
        issue = "章节执行失败，需人工复核：" + type(exc).__name__
        emit(key, "blocked", {})
        draft = prior or dict(
            id=key,
            title=next(c.title for c in CHAPTERS if c.id == key),
            text=issue,
            invalid_references=[issue],
        )
        return {
            **draft,
            "status": "needs-review",
            "research_review": {
                **draft.get("research_review", {}),
                "status": "failed",
                "issues": [issue],
            },
        }


async def thesis_branch(state):
    return {
        "thesis_result": await research_part(state, "thesis")
        if "thesis" in state["chapters"]
        else {}
    }


async def financial_branch(state):
    return {
        "financials_result": await research_part(state, "financials")
        if "financials" in state["chapters"]
        else {}
    }


async def join_parts(state):
    drafts = list(state.get("chapter_drafts", []))
    thesis, financial = state["thesis_result"], state["financials_result"]
    if thesis:
        drafts.append(thesis)
    if financial:
        waiting = any(
            t["status"] == "waiting" for t in financial["research_review"].get("todos", [])
        )
        if waiting and thesis and thesis["research_review"].get("locations"):
            financial = await research_part(
                dict(state, chapter_drafts=drafts), "financials", financial
            )
        if waiting and any(
            t["status"] == "waiting" for t in financial["research_review"].get("todos", [])
        ):
            review = financial["research_review"]
            tasks = [
                dict(t, status="blocked", note="缺少可用投资假设或续跑未完成")
                if t["status"] == "waiting"
                else t
                for t in review["todos"]
            ]
            financial = {
                **financial,
                "research_review": {
                    **review,
                    "todos": tasks,
                    "issues": [*review.get("issues", []), "投资假设未解决"],
                },
            }
            emit("financials", "partial", {t["task"]: t for t in tasks})
        drafts.append(financial)
    status = "draft_incomplete" if has_gaps(drafts) else "draft_complete"
    update = dict(
        stage="write",
        chapter_drafts=drafts,
        chapter_index=len(drafts),
        status=status if len(drafts) == len(state["chapters"]) else "drafting",
        financials_result=financial,
        last_error=None,
    )
    if state.get("skill_version") == "2.4":
        registry, sources = scaffold(
            state["ticker"],
            state["company_name"],
            state["as_of"],
            state["material_buffer"],
            drafts,
            state["evidence"],
        )
        update["skill24_ledger"] = {
            **state.get("skill24_ledger", {}),
            "registry": registry,
            "sources": sources,
            "status": "incomplete",
        }
    return update


def route(state: ResearchState):
    if state["next_action"] == "finish" and state.get("chapter_drafts"):
        return "temporal_validation"
    if state["next_action"] == "collect_reports":
        return "prepare_time"
    if state["next_action"] == "write_chapter" and state["chapters"][state["chapter_index"]] in (
        "thesis",
        "financials",
    ):
        return ["part2", "part3"]
    return END if state["next_action"] in ("stop", "finish") else "execute"


builder = StateGraph(ResearchState)
builder.add_node("supervisor", supervise)
builder.add_node("execute", execute_step)
builder.add_node("temporal_validation", temporal_validation)
builder.add_edge("temporal_validation", END)
builder.add_node("prepare_time", build_temporal_context)
builder.add_edge("prepare_time", "execute")
builder.add_node("part2", thesis_branch)
builder.add_node("part3", financial_branch)
builder.add_node("join_parts", join_parts)
builder.add_edge(["part2", "part3"], "join_parts")
builder.add_edge("join_parts", "supervisor")
builder.add_edge(START, "supervisor")
builder.add_conditional_edges("supervisor", route)
builder.add_edge("execute", "supervisor")
research_graph = builder.compile()


def initial_state(
    ticker: str,
    company_name: str = "",
    depth: str | None = None,
    generate_draft: bool = False,
    chapters: list[str] | None = None,
    skill_version: str = "1.0",
) -> ResearchState:
    if skill_version not in ("1.0", "2.0", "2.4"):
        raise ValueError("不支持的 Skill 版本")
    chosen = chapters if chapters is not None else [c.id for c in CHAPTERS]
    if len(chosen) != len(set(chosen)) or any(c not in {x.id for x in CHAPTERS} for c in chosen):
        raise ValueError("章节 ID 无效或重复")
    return {
        "ticker": ticker.strip().upper(),
        "company_name": company_name.strip(),
        "depth": depth,
        "skill_version": skill_version,
        "as_of": datetime.now(timezone(timedelta(hours=8))).date().isoformat(),
        "chapters": [c.id for c in CHAPTERS if c.id in chosen] if generate_draft else [],
        "material_buffer": [],
        "status": "started",
        "generate_draft": generate_draft,
        "chapter_drafts": [],
        "chapter_index": 0,
        "stage": "start",
        "attempts": {},
        "last_error": None,
        "supervisor_events": [],
        "buffer": {"reports": [], "financial_statements": {}, "web_search": {}},
        "data_quality": {},
    }
