"""Bounded supervisor: model proposes a next step, deterministic guards decide."""

import json
import re

from llm import generate_text

MAX_ITERATIONS = 20
TOOL_CATALOG = {
    "parse_documents": "分批读取已找到的研报 PDF 或新浪研报网页，返回正文片段和失败原因。",
    "index_materials": "建立本地向量索引与可追溯的分组摘要。",
    "supplement_search": "使用博查和海外搜索寻找候选链接；摘要不是正文证据。",
    "write_chapter": "根据已读取的证据，使用所选写作技能生成章节。",
    "stop": "材料不足或无法继续时停止并说明原因。",
}


def task_summary(state: dict) -> dict:
    """Compute factual progress from state; never treat search snippets as evidence."""
    materials = state.get("material_buffer", [])
    evidence = state.get("evidence", [])
    if state.get("as_of") and state.get("ticker"):
        from temporal import eligible_evidence

        evidence = eligible_evidence(state)
    readable_ids = {
        item.get("sourceId")
        for item in evidence
        if item.get("sourceId") and item.get("text", "").strip()
    }
    sources = [item.get("source", {}) for item in materials]
    readable = [source for source in sources if source.get("sourceId") in readable_ids]
    qualified = set()
    for s in readable:
        if s.get("kind") != "research-report" or not s.get("publisher") or not s.get("published"):
            continue
        publisher = re.sub(r"(股份有限公司|有限责任公司|有限公司|研究所|证券)", "", s["publisher"])
        qualified.add((publisher.strip(), s["published"]))
    return {
        "stage": state.get("stage", "start"),
        "ticker": state.get("ticker"),
        "candidate_count": len(sources),
        "readable_source_count": len(readable_ids),
        "qualified_report_count": len(qualified),
        "readable_sources": [
            {"id": s.get("sourceId"), "title": s.get("title"), "publisher": s.get("publisher")}
            for s in readable
        ],
        "read_failures": state.get("document_errors", []),
        "chapters": {
            d["id"]: {
                "status": d.get("research_review", {}).get("status"),
                "gaps": d.get("research_review", {}).get("issues", []),
            }
            for d in state.get("chapter_drafts", [])
        },
        "temporal_context": state.get("temporal_context"),
        "target_readable_reports": 4,
        "note": "合格数量是基于目录类型、机构和日期的保守初筛，同机构同日视为一篇；相关性和正文仍需人工复核。",
        "attempts": state.get("attempts", {}),
        "last_error": state.get("last_error"),
        "retrieval_index": state.get("retrieval_index"),
    }


def allowed_actions(state: dict) -> list[str]:
    stage = state.get("stage", "start")
    attempts = state.get("attempts", {})
    attempted = {e.get("sourceId") for e in state.get("evidence", [])} | {
        e.get("sourceId") for e in state.get("document_errors", [])
    }
    pending = any(
        item.get("source", {}).get("sourceId") not in attempted
        for item in state.get("material_buffer", [])
    )
    if len(state.get("supervisor_events", [])) >= MAX_ITERATIONS:
        return ["stop"]
    if state.get("last_error"):
        if stage in ("company", "reports", "parse") and attempts.get(stage, 0) < 2:
            return [f"retry_{stage}", "stop"]
        return ["stop"]
    if stage == "start":
        return ["resolve_company"]
    if stage == "company":
        return ["collect_reports"]
    if stage == "reports":
        return ["collect_financials"]
    if stage == "financials":
        return ["check_data"]
    if stage == "quality":
        if len(
            state.get("buffer", {}).get("reports", state.get("material_buffer", []))
        ) < 3 and not state.get("attempts", {}).get("supplement"):
            return ["supplement_search"]
        if not state.get("material_buffer"):
            return ["stop"]
        return ["parse_documents"] if state.get("generate_draft") else ["finish"]
    if stage == "supplement":
        if state.get("generate_draft") and pending:
            return ["parse_documents"]
        return (
            ["stop"]
            if state.get("generate_draft") or not state.get("material_buffer")
            else ["finish"]
        )
    if stage == "parse":
        # The company-only pilot may proceed with dated primary evidence; the
        # previous four-report gate remains unchanged for other report modes.
        if state.get("chapters") == ["company"] and state.get("evidence"):
            from company_agent import eligible_evidence

            if eligible_evidence(state):
                return ["index_materials"]
        if (
            task_summary(state)["qualified_report_count"] < 4
            and state.get("buffer", {}).get("filings")
            and any(
                m["source"]["sourceId"] not in attempted for m in state["buffer"].get("reports", [])
            )
        ):
            return ["parse_documents"]
        if task_summary(state)["qualified_report_count"] < 4:
            if pending:
                return (
                    ["parse_documents", "supplement_search"]
                    if not attempts.get("supplement")
                    else ["parse_documents"]
                )
            if not attempts.get("supplement"):
                return ["supplement_search"]
            return ["stop"]
        if not state.get("chapters"):
            return ["finish"]
        return ["index_materials"]
    if stage == "index":
        return ["write_chapter"]
    if stage == "write":
        return (
            ["write_chapter"]
            if state.get("chapter_index", 0) < len(state.get("chapters", []))
            else ["finish"]
        )
    return ["stop"]


async def supervise(state: dict) -> dict:
    allowed = allowed_actions(state)
    action = allowed[0]
    rationale = "按流程约束自动选择下一步。"
    if state.get("stage") == "reports" and not state.get("material_buffer"):
        diagnostics = state.get("source_diagnostics", [])
        rationale = "近一年未找到可用研报。" + "；".join(
            f"{d['source']}：{d['message']}"
            + (f"（最新 {d['latest']}）" if d.get("latest") else "")
            for d in diagnostics
        )
    if action == "write_chapter":
        key = state["chapters"][state["chapter_index"]]
        rationale = (
            "并行调度已选投资逻辑、财务估值章节，汇合后检查等待项。"
            if key in ("thesis", "financials")
            else "启动章节研究 " + key
        )
    if state.get("stage") == "write":
        gaps = [key for key, d in task_summary(state)["chapters"].items() if d["gaps"]]
        if gaps:
            rationale += " 保留待复核项：" + "、".join(gaps)
    origin = "rules"
    context = None
    if action == "supplement_search":
        rationale = "已读取的合格研报不足，执行中英文补充检索；结果作为待核验线索。"
    if state.get("stage") == "supplement":
        search = state.get("buffer", {}).get("web_search", {})
        groups = [search.get("domestic", {}), search.get("international", {})]
        detail = "；".join(
            f"{item.get('provider', '搜索')}：{item.get('message', '无结果')}" for item in groups
        )
        rationale = (
            "补充检索完成。"
            + detail
            + ("；无已验证研报，停止生成。" if action == "stop" else "；继续处理已获取研报。")
        )
    # Ask the model only where there is a real decision; normal steps are deterministic.
    if len(allowed) > 1:
        context = {
            "progress": task_summary(state),
            "stage": state.get("stage"),
            "error": state.get("last_error"),
            "attempts": state.get("attempts", {}),
            "allowed_actions": allowed,
            "tools": TOOL_CATALOG,
            "skill_abstracts": "写作技能用于公司研究与章节撰写；具体内容由写作节点加载。",
        }
        try:
            text = await generate_text(
                messages=[
                    {
                        "role": "system",
                        "content": "你是投研工作流总控，负责判断材料是否充足并推进任务。搜索链接不是已读取研报；不足4篇时继续读取候选或补充搜索，优先读取未尝试候选。工具结果可能失败，遵守给定可选动作和预算。不要编造证据。只能从 allowed_actions 选择，输出 JSON 对象，包含 action 和 reason。",
                    },
                    {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
                ],
                max_tokens=256,
            )
            candidate = json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
            if candidate.get("action") in allowed and isinstance(candidate.get("reason"), str):
                action, rationale, origin = candidate["action"], candidate["reason"][:200], "model"
        except Exception:
            rationale = "总控模型不可用，采用受限规则继续。"
    insufficient = (
        action == "stop"
        and state.get("generate_draft")
        and not state.get("last_error")
        and state.get("stage") in ("quality", "supplement", "parse")
        and task_summary(state)["qualified_report_count"] < 4
    )
    if insufficient:
        rationale = "未达到 4 篇已读取研报的最低目标，停止生成；搜索线索尚未核验。"
    event = {
        "stage": state.get("stage", "start"),
        "action": action,
        "reason": rationale,
        "decision_by": origin,
        "progress": task_summary(state),
    }
    if context is not None:
        event["model_input"] = context
    result = {
        "next_action": action,
        "supervisor_events": [*state.get("supervisor_events", []), event],
    }
    if insufficient:
        result.update({"status": "insufficient_evidence", "last_error": rationale})
    return result
