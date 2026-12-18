"""Export a research draft to Word with a readable source list."""

import io
import re
import tempfile
from pathlib import Path
from typing import Any

from docx import Document
from docx.shared import Cm, Pt

from tools.financial_chart import financial_chart_tool


def export_word(
    company: str,
    ticker: str,
    as_of: str,
    drafts: list[dict[str, Any]],
    materials: list[dict[str, Any]],
    buffer: dict | None = None,
    evidence: list[dict] | None = None,
    skill_version: str = "1.0",
) -> bytes:
    document = Document()
    document.styles["Normal"].font.name = "Arial"
    document.styles["Normal"].font.size = Pt(10.5)
    document.add_heading(f"{company} · 个股研究初稿", 0)
    document.add_paragraph(f"{ticker}　|　截至 {as_of}　|　初稿需人工复核")
    document.add_paragraph(
        "工作底稿：引用仅检查来源编号与位置，不代表事实已逐句核实；预测为材料中的观点，需核验。未执行 Skill 2.4 三表模型及完整门禁。"
    )
    sources = [item["source"] for item in materials if "source" in item]
    source_by_id = {source.get("sourceId"): source for source in sources if source.get("sourceId")}
    numbers = {}
    locators = {}
    pages = {(e.get("sourceId"), str(e.get("page"))) for e in (evidence or [])}

    def cite(match):
        source_id = match.group(1)
        if source_id not in source_by_id or (source_id, match.group(2)) not in pages:
            return "〔来源待核验〕"
        if source_id not in numbers:
            numbers[source_id] = len(numbers) + 1
        number = numbers[source_id]
        is_excerpt = any(
            e.get("sourceId") == match.group(1)
            and str(e.get("page")) == match.group(2)
            and e.get("location_type") == "html_excerpt"
            for e in (evidence or [])
        )
        is_financial = any(
            e.get("sourceId") == match.group(1)
            and str(e.get("page")) == match.group(2)
            and e.get("location_type") == "financial_record"
            for e in (evidence or [])
        )
        location = (
            f"财务记录{match.group(2)}"
            if is_financial
            else f"片段{match.group(2)}"
            if is_excerpt
            else f"第{match.group(2)}页"
        )
        locators.setdefault(source_id, set()).add(location)
        return f"[S{number}]" if skill_version == "2.4" else f"〔{number}，{location}〕"

    financial_bundle = (buffer or {}).get("financial_statements", {})
    statements = (
        financial_bundle.get("statements", {})
        if financial_bundle.get("provider") == "东方财富公开财务接口"
        else {}
    )
    records = statements.get("income_statement", {}).get("records", [])
    has_financial_data = any(
        statements.get(name, {}).get("records")
        for name in ("income_statement", "balance_sheet", "cash_flow")
    )

    def add_financial_data():
        document.add_heading("财务数据概览", level=2)
        document.add_paragraph(
            "历史数据摘要，单位为亿元，币种以各行标注为准。资产负债表为时点值；利润表和现金流量表为报告期累计值，不直接等同于单季度。"
        )
        tables = [
            (
                "income_statement",
                "利润表摘要",
                [("OPERATE_INCOME", "营业收入"), ("PARENT_NETPROFIT", "归母净利润")],
            ),
            (
                "balance_sheet",
                "资产负债表摘要",
                [
                    ("TOTAL_ASSETS", "资产总额"),
                    ("TOTAL_LIABILITIES", "负债总额"),
                    ("TOTAL_EQUITY", "所有者权益"),
                ],
            ),
            (
                "cash_flow",
                "现金流量表摘要",
                [
                    ("NETCASH_OPERATE", "经营现金流净额"),
                    ("NETCASH_INVEST", "投资现金流净额"),
                    ("NETCASH_FINANCE", "筹资现金流净额"),
                ],
            ),
        ]
        table_number = 0
        for statement, title, fields in tables:
            rows = statements.get(statement, {}).get("records", [])
            if not rows:
                continue
            table_number += 1
            document.add_paragraph(f"表 {table_number} {title}（亿元）")
            table = document.add_table(rows=1, cols=len(fields) + 2)
            table.style = "Table Grid"
            for cell, label in zip(
                table.rows[0].cells, ["报告期", "币种", *(label for _, label in fields)]
            ):
                cell.text = label
            for row in rows:
                cells = table.add_row().cells
                cells[0].text = str(row.get("REPORT_DATE") or "")[:10] or "未知"
                cells[1].text = str(row.get("CURRENCY") or "未知")
                for cell, (key, _) in zip(cells[2:], fields):
                    value = row.get(key)
                    cell.text = (
                        f"{value / 1e8:.2f}"
                        if isinstance(value, (int, float)) and not isinstance(value, bool)
                        else "未披露"
                    )
            document.add_paragraph(
                f"来源：东方财富公开财务接口；证券代码 {ticker}；提取截至 {as_of}；请对照原始公告核验。"
            )
        if any(isinstance(row.get("OPERATE_INCOME"), (int, float)) for row in records):
            with tempfile.TemporaryDirectory() as temp:
                chart_path = str(Path(temp) / "revenue.png")
                financial_chart_tool.invoke({"rows": records, "output_path": chart_path})
                document.add_paragraph(
                    "图 1 营业收入（柱状图，亿元，各报告期累计值）"
                    if skill_version == "2.4"
                    else "图：营业收入（各报告期累计值）"
                )
                document.add_picture(chart_path, width=Cm(14))
                document.add_paragraph(
                    "来源：东方财富公开财务接口；报告期与累计口径见横轴，需对照公司公告核验。"
                )

    financial_inserted = False
    for draft in drafts:
        document.add_heading(str(draft.get("title", "章节")), level=1)
        text = re.sub(
            r"\[((?:akshare|sec|sina|cfi|fin|cninfo)-[a-zA-Z0-9]+):p?(\d+)\]",
            cite,
            str(draft.get("text", "")),
            flags=re.I,
        )
        for line in text.splitlines():
            line = re.sub(r"^\s{0,3}#{1,6}\s*", "", line).strip().replace("**", "")
            if line:
                document.add_paragraph(line)
        if (
            has_financial_data
            and not financial_inserted
            and (
                draft.get("id") == "financials"
                or "财务验证与估值定位" in str(draft.get("title", ""))
            )
        ):
            add_financial_data()
            financial_inserted = True
    if has_financial_data and not financial_inserted:
        add_financial_data()
    if numbers:
        document.add_heading("来源索引" if skill_version == "2.4" else "参考资料", level=1)
        for source_id, index in numbers.items():
            source = source_by_id[source_id]
            tag = f"[S{index}]" if skill_version == "2.4" else f"〔{index}〕"
            location_text = "、".join(sorted(locators.get(source_id, set())))
            document.add_paragraph(
                f"{tag}{source.get('title') or '未命名资料'} · {source.get('publisher') or '机构未知'} · {source.get('published') or '日期未知'} · {location_text}\n{source.get('url') or '无原文链接'}"
            )
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()
