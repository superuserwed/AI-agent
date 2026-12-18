"""Yahoo Finance adapter with explicit network diagnostics and verified TLS."""

import asyncio
import os
import re
import shutil
import tempfile
from pathlib import Path

import certifi
import httpx
import pandas as pd
from curl_cffi import requests as curl_requests
from langchain_core.tools import tool

PROBE_URL = "https://query1.finance.yahoo.com/v8/finance/chart/AAPL"


def ca_bundle() -> str:
    """Use certifi's same CA bundle at an ASCII-only path where curl requires it."""
    source = Path(certifi.where())
    if str(source).isascii() or os.name != "nt":
        return str(source)
    candidates = [os.environ.get("LOCALAPPDATA", ""), tempfile.gettempdir()]
    for candidate in candidates:
        if candidate and candidate.isascii():
            target = Path(candidate) / "ResearchMVP" / "certifi-cacert.pem"
            target.parent.mkdir(parents=True, exist_ok=True)
            # Update when certifi changes, rather than keeping a stale trust store.
            if not target.exists() or target.read_bytes() != source.read_bytes():
                shutil.copyfile(source, target)
            return str(target)
    raise RuntimeError("证书路径含非英文字符，请设置英文路径的 LOCALAPPDATA 或 TEMP。")


async def yahoo_health() -> dict:
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
            response = await client.get(PROBE_URL, params={"range": "5d", "interval": "1d"})
        body = response.text
        if response.status_code == 403 and ("mainland China" in body or "中国大陆" in body):
            return {
                "status": "region_unavailable",
                "http_status": 403,
                "message": "Yahoo 页面提示当前网络地区不可使用其服务。",
            }
        if response.status_code == 429:
            return {
                "status": "rate_limited",
                "http_status": 429,
                "message": "Yahoo 请求受限，请稍后重试。",
            }
        if response.status_code != 200:
            return {
                "status": "error",
                "http_status": response.status_code,
                "message": "Yahoo 接口未返回成功状态。",
            }
        data = response.json().get("chart", {})
        if not data.get("result"):
            return {
                "status": "error",
                "http_status": 200,
                "message": "Yahoo 返回的数据格式异常或为空。",
            }
        return {
            "status": "ok",
            "http_status": 200,
            "message": "Yahoo 行情接口可访问；其他数据接口仍需单独验证。",
        }
    except (httpx.HTTPError, ValueError, AttributeError):
        return {
            "status": "error",
            "http_status": None,
            "message": "无法连接 Yahoo，请检查网络及服务状态。",
        }


def _retrieve(ticker: str) -> dict:
    import yfinance as yf

    session = curl_requests.Session(verify=ca_bundle(), impersonate="chrome")
    stock = yf.Ticker(ticker, session=session)
    info = stock.info
    if not info.get("symbol"):
        raise ValueError("Yahoo 未返回有效证券信息")
    statements = {}
    for name, attr in (
        ("balance_sheet", "quarterly_balance_sheet"),
        ("income_statement", "quarterly_income_stmt"),
        ("cash_flow", "quarterly_cashflow"),
    ):
        try:
            frame = getattr(stock, attr)
            records = []
            for col in frame.columns[:4]:
                fields = {str(k): (None if pd.isna(v) else float(v)) for k, v in frame[col].items()}
                records.append({"REPORT_DATE": str(col)[:10], "fields": fields})
            statements[name] = {
                "status": "ok" if records else "empty",
                "records": records,
                "reason": "Yahoo 整理数据，公告日期和历史版本未核验",
            }
        except Exception:
            statements[name] = {"status": "error", "records": [], "reason": "Yahoo 财务表获取失败"}
    return {
        "status": "ok",
        "provider": "Yahoo Finance / yfinance",
        "ticker": ticker,
        "company_name": info.get("longName") or info.get("shortName"),
        "currency": info.get("currency"),
        "statements": statements,
        "notice": "这些是 Yahoo 整理的数据，不等同原始公告；未验证公告时间，不可用于历史时点回测。",
    }


@tool("yahoo_finance")
async def yahoo_finance(ticker: str) -> dict:
    """Fetch US company metadata and quarterly financial tables when Yahoo is reachable."""
    ticker = ticker.strip().upper()
    if not re.fullmatch(r"[A-Z]{1,5}(?:[.-][A-Z])?", ticker):
        raise ValueError("请输入美股代码，例如 AAPL")
    health = await yahoo_health()
    if health["status"] != "ok":
        return {"provider": "Yahoo Finance / yfinance", "ticker": ticker, **health}
    try:
        return await asyncio.to_thread(_retrieve, ticker)
    except Exception:
        return {
            "provider": "Yahoo Finance / yfinance",
            "ticker": ticker,
            "status": "error",
            "message": "Yahoo 公司信息或财务数据获取失败；行情可用不代表财报接口可用。",
        }
