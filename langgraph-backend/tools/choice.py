"""Narrow, read-only Choice financial adapter using the user's activated SDK."""

import asyncio
import math
import re
import threading
from datetime import date, datetime, timezone

from langchain_core.tools import tool

_lock = threading.Lock()
INDICATORS = ("INCOMESTATEMENT_9", "INCOMESTATEMENT_61")


def _read(ticker: str, report_date: str) -> dict:
    try:
        from EmQuantAPI import c
    except (ImportError, OSError):
        return {"status": "not_configured", "message": "未安装或无法加载 Choice SDK", "records": []}
    market = (
        "SH"
        if ticker.startswith(("6", "9"))
        else "SZ"
        if ticker.startswith(("0", "3"))
        else "BJ"
        if ticker.startswith(("4", "8"))
        else None
    )
    if not market:
        return {"status": "unsupported", "message": "无法确定证券交易所", "records": []}
    with _lock:
        try:
            login = c.start("", lambda message: 1)
            if login.ErrorCode:
                return {
                    "status": "login_failed",
                    "message": f"Choice 登录失败，错误码 {login.ErrorCode}",
                    "records": [],
                }
            try:
                code = f"{ticker}.{market}"
                data = c.css(
                    code,
                    ",".join(INDICATORS),
                    f"ReportDate={report_date.replace('-', '')},Ispandas=0",
                )
                if data.ErrorCode:
                    return {
                        "status": "error",
                        "message": f"Choice 财务查询失败，错误码 {data.ErrorCode}",
                        "records": [],
                    }
                values = data.Data.get(code)
                if not isinstance(values, (list, tuple)) or len(values) != len(INDICATORS):
                    return {
                        "status": "empty",
                        "message": "Choice 未返回预期财务字段",
                        "records": [],
                    }
                values = [
                    float(v) if isinstance(v, (int, float)) and math.isfinite(v) else None
                    for v in values
                ]
                records = [
                    {"indicator": indicator, "value": value}
                    for indicator, value in zip(INDICATORS, values)
                    if value is not None
                ]
                return {
                    "status": "ok" if records else "empty",
                    "message": "Choice 财务指标查询；仅两项，券商研报权限尚未确认",
                    "records": records,
                }
            finally:
                c.stop()
        except Exception:
            return {"status": "error", "message": "Choice SDK 初始化或查询失败", "records": []}


@tool("choice_financial_metrics")
async def choice_financial_metrics(ticker: str, report_date: str) -> dict:
    """Read two Choice financial indicators for a specified disclosed A-share reporting period."""
    if not re.fullmatch(r"\d{6}", ticker):
        raise ValueError("请输入六位 A 股代码")
    date.fromisoformat(report_date)
    result = await asyncio.to_thread(_read, ticker, report_date)
    return {
        "provider": "Choice 量化接口",
        "ticker": ticker,
        "report_date": report_date,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "notice": "仅两项财务指标；Choice 历史修订时点尚未核验，不等同完整三表或历史时点快照。",
        **result,
    }
