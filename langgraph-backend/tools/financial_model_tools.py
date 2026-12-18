"""Local, bounded financial spreadsheet adapters. Shortcut stays suspended."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from langchain_core.tools import tool
from openpyxl import load_workbook

PROJECT = Path(__file__).resolve().parents[2]
WORKSPACE = PROJECT
OUTPUT = PROJECT / "langgraph-backend" / "output"
MAX_WORKBOOK_BYTES = 25 * 1024 * 1024


def _input_path(value: str) -> Path:
    path = Path(value).expanduser().resolve()
    if (
        not path.is_relative_to(WORKSPACE.resolve())
        or path.suffix.lower() != ".xlsx"
        or not path.is_file()
    ):
        raise ValueError("输入必须是项目工作区内存在的 .xlsx 文件")
    if path.stat().st_size > MAX_WORKBOOK_BYTES:
        raise ValueError("工作簿超过 25 MB")
    return path


@tool("shortcut_financial_model")
def shortcut_financial_model() -> dict:
    """Shortcut is suspended by the user; report status without login or execution."""
    return {
        "status": "suspended",
        "message": "按用户要求封存 Shortcut；没有尝试登录、授权或运行模型。",
    }


@tool("formualizer_financial_spreadsheet")
def formualizer_financial_spreadsheet(action: str, input_path: str, output_name: str = "") -> dict:
    """Inspect an XLSX or recalculate formulas on a new copy using local Formualizer; not a financial-model verifier."""
    if action not in ("inspect", "recalculate"):
        raise ValueError("action 必须为 inspect 或 recalculate")
    source = _input_path(input_path)
    if action == "inspect":
        workbook = load_workbook(source, read_only=True, data_only=False, keep_links=False)
        try:
            sheets = []
            for sheet in workbook:
                formulas = sum(
                    1 for row in sheet.iter_rows() for cell in row if cell.data_type == "f"
                )
                sheets.append(
                    {
                        "name": sheet.title,
                        "rows": sheet.max_row,
                        "columns": sheet.max_column,
                        "formulas": formulas,
                    }
                )
        finally:
            workbook.close()
        return {
            "status": "ok",
            "sheets": sheets,
            "message": "仅检查工作簿结构；未证明财务模型正确。",
        }
    if (
        not output_name
        or Path(output_name).name != output_name
        or Path(output_name).suffix.lower() != ".xlsx"
    ):
        raise ValueError("输出必须是 output 目录中的 .xlsx 文件名")
    OUTPUT.mkdir(exist_ok=True)
    destination = (OUTPUT / output_name).resolve()
    if (
        not destination.is_relative_to(OUTPUT.resolve())
        or destination == source
        or destination.exists()
    ):
        raise ValueError("输出文件已存在、路径无效或会覆盖原文件")
    handle = tempfile.NamedTemporaryFile(suffix=".xlsx", prefix="recalc_", dir=OUTPUT, delete=False)
    tmp = Path(handle.name)
    handle.close()
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-m",
                "formualizer",
                "recalc",
                str(source),
                "-o",
                str(tmp),
                "--external-links",
                "refuse",
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf8",
            errors="replace",
            timeout=120,
        )
        try:
            info = json.loads(result.stdout)
        except (json.JSONDecodeError, TypeError):
            info = {}
        if result.returncode != 0 or info.get("error_cells", 0) > 0 or not info.get("written"):
            return {
                "status": "error",
                "return_code": result.returncode,
                "formula_cells": info.get("formula_cells"),
                "error_cells": info.get("error_cells"),
                "message": "公式重算未通过，未保存结果；请检查公式兼容性或外部链接。",
            }
        try:
            with destination.open("xb") as dest, tmp.open("rb") as src:
                shutil.copyfileobj(src, dest)
        except FileExistsError:
            raise ValueError("输出文件已存在，不会覆盖")
        return {
            "status": "ok",
            "output_path": str(destination),
            "formula_cells": info.get("formula_cells"),
            "error_cells": info.get("error_cells"),
            "message": "公式缓存已重算；不等于财务勾稽已通过或模型已验证。",
        }
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": "公式重算超时，未保存结果。"}
    finally:
        tmp.unlink(missing_ok=True)


FINANCIAL_MODEL_TOOLS = (shortcut_financial_model, formualizer_financial_spreadsheet)
