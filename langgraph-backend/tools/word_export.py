"""Export a research draft to Word with a readable source list."""
import io
import re
from typing import Any
from docx import Document
from docx.shared import Pt


def export_word(company: str, ticker: str, as_of: str, drafts: list[dict[str, Any]], materials: list[dict[str, Any]]) -> bytes:
    document = Document()
    document.styles["Normal"].font.name = "Arial"
    document.styles["Normal"].font.size = Pt(10.5)
    document.add_heading(f"{company} · 个股研究初稿", 0)
    document.add_paragraph(f"{ticker}　|　截至 {as_of}　|　初稿需人工复核")
    sources = [item["source"] for item in materials if "source" in item]
    numbers = {source.get("sourceId"): index + 1 for index, source in enumerate(sources)}
    def cite(match):
        number = numbers.get(match.group(1))
        location = f"片段{match.group(2)}" if match.group(1).startswith("sec-") else f"第{match.group(2)}页"
        return f"〔{number}，{location}〕" if number else "〔来源待核验〕"
    for draft in drafts:
        document.add_heading(str(draft.get("title", "章节")), level=1)
        text = re.sub(r"\[((?:akshare|sec)-[a-zA-Z0-9]+):p(\d+)\]", cite, str(draft.get("text", "")), flags=re.I)
        for line in text.splitlines():
            line = re.sub(r"^\s{0,3}#{1,6}\s*", "", line).strip().replace("**", "")
            if line:
                document.add_paragraph(line)
    document.add_heading("参考资料", level=1)
    for index, source in enumerate(sources, 1):
        document.add_paragraph(f"〔{index}〕{source.get('title') or '未命名资料'} · {source.get('publisher') or '机构未知'} · {source.get('published') or '日期未知'}\n{source.get('url') or '无原文链接'}")
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()
