"""Bounded supervisor: model proposes a next step, deterministic guards decide."""
import json
from llm import generate_text


def allowed_actions(state: dict) -> list[str]:
    stage = state.get("stage", "start")
    attempts = state.get("attempts", {})
    if state.get("last_error"):
        if stage in ("company", "reports", "parse") and attempts.get(stage, 0) < 2:
            return [f"retry_{stage}", "stop"]
        return ["stop"]
    if stage == "start": return ["resolve_company"]
    if stage == "company": return ["collect_reports"]
    if stage == "reports":
        return ["collect_financials"]
    if stage == "financials": return ["check_data"]
    if stage == "quality":
        if not state.get("material_buffer"): return ["stop"]
        return ["parse_documents"] if state.get("generate_draft") else ["finish"]
    if stage == "parse":
        if not state.get("evidence"): return ["stop"]
        if not state.get("chapters"): return ["finish"]
        return ["write_chapter"]
    if stage == "write":
        return ["write_chapter"] if state.get("chapter_index", 0) < len(state.get("chapters", [])) else ["finish"]
    return ["stop"]


async def supervise(state: dict) -> dict:
    allowed = allowed_actions(state)
    action = allowed[0]
    rationale = "按流程约束自动选择下一步。"
    if state.get("stage") == "reports" and not state.get("material_buffer"):
        diagnostics = state.get("source_diagnostics", [])
        rationale = "近一年未找到可用研报。" + "；".join(f"{d['source']}：{d['message']}" + (f"（最新 {d['latest']}）" if d.get('latest') else "") for d in diagnostics)
    origin = "rules"
    # Ask the model only where there is a real decision; normal steps are deterministic.
    if len(allowed) > 1:
        context = {"stage": state.get("stage"), "error": state.get("last_error"),
                   "attempts": state.get("attempts", {}), "allowed_actions": allowed}
        try:
            text = await generate_text(messages=[{"role": "system", "content": "你是投研工作流总控。只能从 allowed_actions 选择，输出 JSON 对象，包含 action 和 reason。对于暂时性外部服务错误可重试一次。"}, {"role": "user", "content": json.dumps(context, ensure_ascii=False)}], max_tokens=256)
            candidate = json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
            if candidate.get("action") in allowed and isinstance(candidate.get("reason"), str):
                action, rationale, origin = candidate["action"], candidate["reason"][:200], "model"
        except Exception:
            rationale = "总控模型不可用，采用受限规则继续。"
    event = {"stage": state.get("stage", "start"), "action": action, "reason": rationale, "decision_by": origin}
    return {"next_action": action, "supervisor_events": [*state.get("supervisor_events", []), event]}
