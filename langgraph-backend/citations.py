"""Normalize known citation variants without inventing missing evidence."""

import re

PATTERN = re.compile(
    r"\[(?:来源\s*ID\s*[:：]\s*)?((?:akshare|sec|sina|cfi|fin|cninfo)-[a-zA-Z0-9]+):p?(\d+)\]", re.I
)


def normalize_citations(text: str, evidence: list[dict]) -> tuple[str, list[str]]:
    valid = {(e.get("sourceId"), str(e.get("page"))) for e in evidence}
    invalid = []
    matched = 0

    def replace(match):
        nonlocal matched
        source, page = match.groups()
        if (source, page) not in valid:
            invalid.append(f"{source}:p{page}")
            return "〔来源待核验〕"
        matched += 1
        return f"[{source}:p{page}]"

    result = PATTERN.sub(replace, text)
    invalid.extend(re.findall(r"\[(S\d+(?::p\d+)?)\]", result, flags=re.I))
    if not matched:
        invalid.append("未识别到有效格式的来源引用")
    return result, invalid
