"""Point-in-time eligibility, retrieval and review. Dates are ISO calendar days."""

import re
from datetime import date, timedelta

INTENTS = ["latest", "historical", "trend", "forecast", "structural", "event"]
FIELDS = (
    "published",
    "report_period",
    "effective_at",
    "retrieved_at",
    "temporal_type",
    "updated_at",
)
FORECAST = re.compile(r"预计|预测|规划|计划|目标价|20\d\d[Ee]|forecast|expected", re.I)
CURRENT = re.compile("目前|当前|现有|最新|截至目前|已经实现")
CITE = re.compile(r"\[([\w-]+):p?(\d+)\]")


def day(value):
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return ""


def tag(item):
    kind = item.get("temporal_type") or "unknown"
    text = item.get("text", "")
    if kind in ("mixed", "forecast"):
        kind = "unknown"
    if item.get("location_type") == "financial_record":
        kind = "actual"
    elif item.get("filing_type") == "announcement":
        kind = "event"
    elif FORECAST.search(text):
        kind = "mixed" if re.search(r"实际|已实现|20\d\dA|同比|报告期内", text) else "forecast"
    elif kind == "unknown" and re.search("任免|生效|投产|回购|公告", text):
        kind = "event"
    return {
        **item,
        "temporal_type": kind,
        "report_period": day(item.get("report_period")),
        "effective_at": day(item.get("effective_at")),
        "updated_at": day(item.get("updated_at")),
    }


def eligible_evidence(state):
    cutoff = day(state.get("as_of"))
    sources = {
        m["source"].get("sourceId"): m["source"]
        for m in state.get("material_buffer", [])
        if m.get("source")
    }
    result = []
    for row in state.get("evidence", []):
        src = sources.get(row.get("sourceId"), {})
        ticker = row.get("ticker") or src.get("ticker")
        published = day(row.get("published") or src.get("published"))
        if not published or published > cutoff or str(ticker).upper() != state["ticker"].upper():
            continue
        if src.get("ticker") and str(src["ticker"]).upper() != state["ticker"].upper():
            continue
        if not row.get("sourceId") or not row.get("page") or not str(row.get("text") or "").strip():
            continue
        item = tag(
            {
                **{k: src.get(k) for k in FIELDS},
                **row,
                "retrieved_at": row.get("retrieved_at")
                or src.get("retrievedAt")
                or src.get("retrieved_at"),
                "ticker": ticker,
                "published": published,
            }
        )
        if item["updated_at"] > cutoff or day(src.get("published")) > cutoff:
            continue
        if item["temporal_type"] == "actual" and item["report_period"] > published:
            continue
        result.append(item)
    return result


def context(rows, cutoff):
    actual = [
        e
        for e in rows
        if (e["temporal_type"] == "actual" or e.get("filing_type") in ("annual", "interim"))
        and e["report_period"]
    ]
    periods = sorted({e["report_period"] for e in actual}, reverse=True)
    latest = periods[0] if periods else None
    return dict(
        as_of=cutoff,
        latest_financial_period=latest,
        previous_period=next(iter(periods[1:]), None),
        latest_annual_period=next((p for p in periods if p.endswith("-12-31")), None),
        latest_disclosure=max(
            (e["published"] for e in actual if e["report_period"] == latest), default=None
        ),
        recent_since=(date.fromisoformat(cutoff) - timedelta(days=14)).isoformat(),
        scope="仅限已取得的有效记录，未知日期不得推定为当前。",
    )


def rank(rows, intent="latest", period="", cutoff=""):
    if cutoff:
        rows = [
            e
            for e in rows
            if day(e.get("published"))
            and day(e["published"]) <= cutoff
            and day(e.get("updated_at")) <= cutoff
        ]
    if intent not in INTENTS:
        raise ValueError("未知时间意图")
    if (
        not isinstance(period, str)
        or period
        and not re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", period)
    ):
        raise ValueError("报告期须为年份或 ISO 日期")

    def stamp(e):
        return e.get("report_period") or e.get("effective_at") or e.get("published") or ""

    def accept(e):
        kind = e.get("temporal_type")
        if period and not (e.get("report_period") or "").startswith(period):
            return False
        if intent == "historical" and not period:
            return bool(e.get("report_period")) and kind not in ("forecast", "mixed")
        if intent == "forecast":
            return kind in ("forecast", "mixed")
        if intent == "event":
            return kind == "event" or bool(e.get("effective_at"))
        if intent == "structural":
            return True
        return kind not in ("forecast", "mixed") and (not cutoff or stamp(e) <= cutoff)

    selected = sorted(
        filter(accept, rows),
        key=lambda e: (
            e.get("published") if intent == "forecast" else stamp(e),
            e.get("published") or "",
        ),
        reverse=True,
    )
    if intent == "trend":
        # Keep different metrics from the same period.
        return [e for e in selected if e.get("report_period")]
    return selected


def validate_time(text, used, pool, cutoff):
    refs = {(e["sourceId"], str(e["page"])): e for e in used}
    issues = set()
    latest = {}
    for e in pool:
        if e.get("temporal_type") == "actual":
            key = e["sourceId"]
            latest[key] = max(latest.get(key, ""), e.get("report_period") or "")
    for sentence in re.split(r"[。！？\n]", text):
        for key in CITE.findall(sentence):
            e = refs.get(key)
            if not e:
                continue
            label = f"{key[0]}:p{key[1]}"
            if day(e.get("published")) > cutoff or day(e.get("updated_at")) > cutoff:
                issues.add(label + " 超过截止日")
            if CURRENT.search(sentence) and not FORECAST.search(CITE.sub("", sentence)):
                if e.get("temporal_type") == "actual" and not e.get("report_period"):
                    issues.add(label + " 缺少报告期，不能确认现状")
                if (
                    e.get("temporal_type") in ("forecast", "mixed")
                    or (e.get("effective_at") or "") > cutoff
                ):
                    issues.add(label + " 预测、混合或未生效材料不能单独确认现状")
                if e.get("report_period") and e["report_period"] < latest.get(key[0], ""):
                    issues.add(label + " 引用旧期数据描述当前情况，请核对 " + latest[key[0]])
    return sorted(issues)


def temporal_validation(state):
    """Final cross-chapter pass, including evidence acquired after the initial index."""
    pool = eligible_evidence(state)
    findings = {}
    for draft in state.get("chapter_drafts", []):
        issues = validate_time(draft["text"], pool, pool, state["as_of"])
        allowed = {(e["sourceId"], str(e["page"])) for e in pool}
        for sid, page in CITE.findall(draft["text"]):
            if (sid, page) not in allowed:
                issues.append(f"{sid}:p{page} 不属于有效截止日证据")
        if issues:
            findings[draft["id"]] = sorted(set(issues))
    result = {"temporal_issues": findings}
    if findings:
        result["status"] = "draft_incomplete"
    return result
