"""Part 1 reads through fixed providers. Only dated, parsed pages enter shared state."""

import asyncio

from financial_evidence import financial_evidence
from providers.report_sources import find_reports
from tools.document_parser import parse_research_documents
from tools.domestic_search import domestic_research_search
from tools.financials import search_financial_statements
from tools.lead_validator import validate_leads

TOOLS = {
    "read_filings": "按年报、季度报告或公告标题查询巨潮资讯未读披露全文，最多三份。",
    "read_more_reports": "读取未读研报，优先匹配主题，目录不足时重新查询东方财富和新浪。每次最多三份。",
    "discover_reports": "博查按主题补搜券商研报，核验新浪和中财网链接并解析正文。搜索摘要不可引用。",
    "read_statements": "查三表科目或期间，缺少记录时请求东方财富。不能替代公告原文。",
}


async def acquire(state, name, query, evidence, delta):
    ticker, cutoff = state["ticker"], state["as_of"]
    known = [*state.get("material_buffer", []), *delta["materials"]]
    if name == "read_statements":
        if any(e.get("location_type") == "financial_record" for e in evidence):
            return [], [], "已加载原始记录"
        data = await search_financial_statements.ainvoke(dict(ticker=ticker, as_of=cutoff))
        sources, pages = financial_evidence(ticker, data)
        if pages:
            delta["financial_statements"] = data
        return sources, pages, data.get("status", "已查财务接口")

    attempted = {e["sourceId"] for e in evidence} | set(delta["attempted"])
    if name == "read_filings":
        pool = state.get("buffer", {}).get("filings", [])
    elif name == "discover_reports":
        search = await domestic_research_search.ainvoke(
            dict(query=f"{state['company_name']} {ticker} {query} 券商研报", limit=6)
        )
        if not search.get("results"):
            return [], [], search.get("message", "未返回线索")
        pool, _ = await validate_leads(search["results"], ticker, cutoff, known)
    else:
        pool = list(known)
        if not any(
            m["source"].get("kind") == "research-report"
            and m["source"]["sourceId"] not in attempted
            for m in pool
        ):
            pool, _ = await find_reports(ticker, cutoff)
    candidates = {}
    for m in pool:
        src = m["source"]
        sid = src.get("sourceId")
        if (
            sid
            and sid not in attempted
            and src.get("ticker") == ticker
            and (
                src.get("filing_type")
                if name == "read_filings"
                else src.get("kind") == "research-report"
            )
            and src.get("published")
            and str(src["published"])[:10] <= cutoff
        ):
            candidates[sid] = m
    ranked = sorted(
        candidates.values(),
        key=lambda m: sum(word in m["source"].get("title", "") for word in query.split()),
        reverse=True,
    )[:3]
    if not ranked:
        return [], [], "没有新增且已核验的研报，请切换来源"
    meta = {m["source"]["sourceId"]: m["source"] for m in ranked}
    delta["attempted"].extend(meta)
    parsed = await parse_research_documents.ainvoke({"materials": ranked})
    pages = [
        {
            **p,
            **{
                k: meta[p["sourceId"]].get(k)
                for k in ("ticker", "published", "publisher", "report_period", "filing_type")
            },
        }
        for p in parsed["pages"]
        if p.get("sourceId") in meta
    ]
    delta["failures"].extend(parsed["failures"])
    return ranked, pages, f"读取 {len(ranked)} 份，失败 {len(parsed['failures'])} 份"


async def fetch(state, name, query, evidence, delta, eligible):
    try:
        sources, pages, note = await asyncio.wait_for(
            acquire(state, name, query, evidence, delta), 45
        )
    except Exception as exc:
        return f"补充失败 {type(exc).__name__}，请切换工具或记录缺口"
    valid = eligible(dict(state, evidence=pages, material_buffer=sources))
    ids = {p["sourceId"] for p in valid}
    delta["materials"].extend(m for m in sources if m["source"]["sourceId"] in ids)
    delta["pages"].extend(valid)
    evidence.extend(valid)
    return f"{note}，新增 {len(valid)} 个可检索位置"
