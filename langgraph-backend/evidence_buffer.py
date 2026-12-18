"""Lightweight multi-label partitions aligned with research chapter purposes."""

from temporal import FIELDS, tag

TOPICS = {
    "macro": ("宏观", "经济周期", "利率", "通胀", "政策", "汇率", "macro", "inflation"),
    "company": (
        "公司",
        "业务",
        "产品",
        "客户",
        "管理层",
        "治理",
        "竞争",
        "市占率",
        "产能",
        "行业",
        "company",
        "business",
    ),
    "thesis": (
        "投资逻辑",
        "增长",
        "驱动",
        "预期差",
        "催化",
        "供需",
        "价格",
        "空间",
        "盈利预测",
        "growth",
        "demand",
    ),
    "financials": (
        "营收",
        "收入",
        "利润",
        "现金流",
        "资产",
        "负债",
        "毛利",
        "财务",
        "估值",
        "市盈率",
        "revenue",
        "cash flow",
        "valuation",
    ),
    "risks": ("风险", "不及预期", "不确定", "下滑", "风险提示", "risk", "uncertainty"),
    "conclusion": (
        "核心观点",
        "投资建议",
        "投资评级",
        "目标价",
        "结论",
        "摘要",
        "recommendation",
        "outlook",
    ),
}
CHAPTER_TOPICS = {
    "company": ("company", "macro"),
    "thesis": ("thesis", "macro", "conclusion"),
    "financials": ("financials",),
    "risks": ("risks",),
    "conclusion": ("conclusion", "thesis", "risks"),
}


def partition_evidence(evidence):
    chunks = []
    partitions = {key: [] for key in (*TOPICS, "unclassified")}
    for item in evidence:
        text = item.get("text", "")
        # Preserve exact text and offsets; no summarization or deletion.
        for start in range(0, len(text), 1200):
            piece = text[start : start + 1200]
            lowered = piece.lower()
            scores = {
                name: sum(lowered.count(word.lower()) for word in terms)
                for name, terms in TOPICS.items()
            }
            labels = [name for name, score in scores.items() if score]
            if not labels:
                labels = ["unclassified"]
            chunk = {
                "sourceId": item.get("sourceId"),
                "title": item.get("title"),
                "publisher": item.get("publisher"),
                "published": item.get("published"),
                "ticker": item.get("ticker"),
                "page": item.get("page"),
                "location_type": item.get("location_type", "pdf_page"),
                "start": start,
                "end": start + len(piece),
                "text": piece,
                "scores": scores,
                "labels": labels,
                "label_method": "keyword_multilabel_v1",
            }
            chunk = tag({**{k: item.get(k) for k in FIELDS}, **chunk})
            idx = len(chunks)
            chunks.append(chunk)
            for label in labels:
                partitions[label].append(idx)
    return {"chunks": chunks, "partitions": partitions, "method": "keyword_multilabel_v1"}


def select_chapter(partitioned, chapter, max_chunks=12):
    chunks = partitioned.get("chunks", [])
    indexes = set()
    topics = CHAPTER_TOPICS.get(chapter, ())
    for topic in topics:
        indexes.update(partitioned.get("partitions", {}).get(topic, []))
    # Unknown content is never silently treated as relevant: no match means an explicit gap.
    ranked = sorted(indexes, key=lambda i: (-sum(chunks[i]["scores"].get(t, 0) for t in topics), i))
    groups = {}
    for i in ranked:
        groups.setdefault(chunks[i]["sourceId"], []).append(i)
    selected = []
    while groups and len(selected) < max_chunks:
        for key in list(groups):
            selected.append(groups[key].pop(0))
            if not groups[key]:
                del groups[key]
            if len(selected) >= max_chunks:
                break
    return [chunks[i] for i in selected]
