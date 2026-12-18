"""A-share company search and recent research report metadata from AKShare."""

import hashlib
import re
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

import akshare as ak
import pandas as pd

PREFERRED = (
    "中信证券",
    "中金公司",
    "华泰证券",
    "国泰海通",
    "国泰君安",
    "海通证券",
    "招商证券",
    "广发证券",
    "中信建投",
    "申万宏源",
    "银河证券",
    "兴业证券",
    "国信证券",
)


@lru_cache(maxsize=1)
def companies_table():
    return ak.stock_info_a_code_name()


def search_companies(query):
    query = query.strip()
    if not query:
        return []
    if re.fullmatch(r"\d{6}", query):
        # Resolve identity from the company directory, including companies with
        # no analyst reports. The separate report source is a fallback only.
        directory_error = None
        try:
            table = companies_table()
            exact = table[table["code"].astype(str).str.zfill(6) == query]
            if not exact.empty:
                return [{"ticker": query, "name": str(exact.iloc[0]["name"]), "industry": None}]
        except Exception as exc:
            directory_error = exc
        try:
            reports = ak.stock_research_report_em(symbol=query)
        except Exception:
            if directory_error is not None:
                raise directory_error
            raise
        if reports.empty:
            if directory_error is not None:
                raise directory_error
            return []
        return [{"ticker": query, "name": str(reports.iloc[0]["股票简称"]), "industry": None}]
    table = companies_table()
    matches = table[
        table["code"].astype(str).str.contains(query, case=False, regex=False)
        | table["name"].astype(str).str.contains(query, case=False, regex=False)
    ]
    return [
        {"ticker": str(row["code"]), "name": str(row["name"]), "industry": None}
        for _, row in matches.head(20).iterrows()
    ]


def search_materials(payload):
    ticker = payload.get("ticker", "")
    match = re.fullmatch(r"(\d{6})(?:\.(?:SH|SZ|BJ))?", ticker, re.I)
    if not match:
        raise ValueError("请输入六位 A 股代码。")
    if payload.get("kind") == "financial-report":
        return []
    rows = ak.stock_research_report_em(symbol=match.group(1))
    today = datetime.now(timezone(timedelta(hours=8))).date()
    since = max(
        date.fromisoformat(payload["from"]) if payload.get("from") else today - timedelta(days=365),
        today - timedelta(days=365),
    )
    until = date.fromisoformat(payload["until"]) if payload.get("until") else today
    seen = set()
    candidates = []
    retrieved = datetime.now(timezone.utc).isoformat()
    for _, row in rows.iterrows():
        published = pd.to_datetime(row.get("日期"), errors="coerce")
        if pd.isna(published) or not since <= published.date() <= until:
            continue
        title = str(row.get("报告名称") or "").strip()
        publisher = str(row.get("机构") or "").strip()
        url = row.get("报告PDF链接")
        url = str(url) if pd.notna(url) and str(url).startswith("https://") else None
        if not title or title == "nan":
            continue
        key = (publisher, title)
        if key in seen:
            continue
        seen.add(key)
        preferred = any(name in publisher for name in PREFERRED)
        identity = url or "|".join([ticker, publisher, title, published.date().isoformat()])
        source = {
            "sourceId": "akshare-" + hashlib.sha256(identity.encode()).hexdigest()[:20],
            "ticker": ticker,
            "kind": "research-report",
            "title": title,
            "publisher": publisher if publisher != "nan" else None,
            "published": published.date().isoformat(),
            "url": url,
            "fileId": None,
            "retrievedAt": retrieved,
            "linkStatus": "unchecked",
        }
        reason = (
            "近一年个股研报"
            + ("；机构属于当前优先名单" if preferred else "；按发布日期排序")
            + "。来源：东方财富（AKShare）；原文链接待核验。"
        )
        candidates.append((preferred, published.date(), {"source": source, "reason": reason}))
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in candidates[:8]]
