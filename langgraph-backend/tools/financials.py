"""Retrieve reported A-share statements without synthesizing financial values."""

import math
from datetime import date, datetime

import akshare as ak
import pandas as pd
from langchain_core.tools import tool

STATEMENTS = {
    "balance_sheet": ak.stock_balance_sheet_by_report_em,
    "income_statement": ak.stock_profit_sheet_by_report_em,
    "cash_flow": ak.stock_cash_flow_sheet_by_report_em,
}


def clean(value):
    if value is None or (isinstance(value, float) and not math.isfinite(value)) or pd.isna(value):
        return None
    if isinstance(value, (date, datetime, pd.Timestamp)):
        return value.isoformat()
    if hasattr(value, "item"):
        return clean(value.item())
    return value


def fetch_one(name: str, symbol: str, as_of: str) -> dict:
    try:
        frame = STATEMENTS[name](symbol=symbol)
        if "NOTICE_DATE" not in frame.columns:
            return {
                "status": "unavailable",
                "records": [],
                "reason": "未提供公告日期，无法判断截止日可用性",
            }
        notice = pd.to_datetime(frame["NOTICE_DATE"], errors="coerce")
        mask = notice.notna() & (notice.dt.date <= date.fromisoformat(as_of))
        if "UPDATE_DATE" in frame.columns:
            updated = pd.to_datetime(frame["UPDATE_DATE"], errors="coerce")
            mask &= updated.notna() & (updated.dt.date <= date.fromisoformat(as_of))
        eligible = frame[mask].copy()
        if "REPORT_DATE" in eligible.columns:
            eligible = eligible.sort_values("REPORT_DATE", ascending=False)
        records = [
            {str(k): clean(v) for k, v in row.items()}
            for row in eligible.head(4).to_dict(orient="records")
        ]
        return {"status": "ok" if records else "empty", "records": records, "reason": None}
    except Exception:
        return {"status": "error", "records": [], "reason": "财务数据源不可用或返回格式异常"}


@tool("search_financial_statements")
async def search_financial_statements(ticker: str, as_of: str) -> dict:
    """Fetch raw balance sheet, income statement, and cash-flow records available by as_of (YYYY-MM-DD)."""
    from providers.eastmoney_provider import statements

    return await statements(ticker, as_of)
