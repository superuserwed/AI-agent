"""Render validated financial series through Skill 2.4's chart renderer."""

import importlib.util
import math
from pathlib import Path

from langchain_core.tools import tool


def render_financial_chart(rows: list[dict], output_path: str) -> str:
    points = []
    for row in rows:
        value = row.get("OPERATE_INCOME")
        period = str(row.get("REPORT_DATE") or "")[:10]
        if period and isinstance(value, (int, float)) and math.isfinite(value):
            points.append((period, value / 100000000))
    points.sort()
    if not points:
        raise ValueError("没有可用于制图的营业收入数据")
    module_path = (
        Path(__file__).resolve().parents[2]
        / "skills"
        / "research-v2.4"
        / "scripts"
        / "charts.py"
    )
    spec = importlib.util.spec_from_file_location("research_skill24_charts", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("找不到 Skill 2.4 图表脚本")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.render(
        "bar",
        output_path,
        x=[p[0] for p in points],
        values=[p[1] for p in points],
        ylabel="营业收入（亿元，报告期累计）",
    )


@tool("render_financial_chart")
def financial_chart_tool(rows: list[dict], output_path: str) -> str:
    """Render a revenue bar chart from supplied Eastmoney financial records."""
    return render_financial_chart(rows, output_path)
