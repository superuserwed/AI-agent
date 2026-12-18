"""Direct access to Eastmoney's public website report catalog, not Choice API."""

import asyncio
import hashlib
import re
from datetime import date, datetime, timedelta, timezone

import httpx
from bs4 import BeautifulSoup

REPORT_URL = "https://reportapi.eastmoney.com/report/list"


async def reports(ticker: str, as_of: str, days: int = 365) -> list[dict]:
    if not re.fullmatch(r"\d{6}", ticker):
        raise ValueError("请输入六位 A 股代码")
    upper = date.fromisoformat(as_of)
    lower = upper - timedelta(days=days)
    params = {
        "industryCode": "*",
        "pageSize": 100,
        "industry": "*",
        "rating": "*",
        "ratingChange": "*",
        "beginTime": lower.isoformat(),
        "endTime": upper.isoformat(),
        "pageNo": 1,
        "fields": "",
        "qType": "0",
        "orgCode": "",
        "code": ticker,
        "rcode": "",
        "p": 1,
        "pageNum": 1,
        "pageNumber": 1,
    }
    collected = []
    async with httpx.AsyncClient(timeout=20) as client:
        for page in range(1, 6):
            params.update(pageNo=page, p=page, pageNum=page, pageNumber=page)
            response = await client.get(REPORT_URL, params=params)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data.get("data"), list):
                raise ValueError("东方财富研报接口返回格式异常")
            collected.extend(data["data"])
            if page >= int(data.get("TotalPage") or 0):
                break
    items, seen = [], set()
    for row in collected:
        try:
            published = date.fromisoformat(str(row.get("publishDate", ""))[:10])
        except ValueError:
            continue
        title = (row.get("title") or "").strip()
        code = str(row.get("infoCode") or "")
        if row.get("stockCode") != ticker or not title or not lower <= published <= upper:
            continue
        identity = code or title
        if identity in seen:
            continue
        seen.add(identity)
        url = (
            f"https://pdf.dfcfw.com/pdf/H3_{code}_1.pdf"
            if re.fullmatch(r"[A-Za-z0-9]+", code)
            else None
        )
        # Preserve the legacy ID scheme so existing PDF parser and citation rendering continue to work.
        sid = "akshare-" + hashlib.sha256((url or f"{ticker}|{identity}").encode()).hexdigest()[:20]
        source = {
            "sourceId": sid,
            "ticker": ticker,
            "kind": "research-report",
            "title": title,
            "publisher": row.get("orgSName") or row.get("orgName"),
            "published": published.isoformat(),
            "url": url,
            "fileId": None,
            "retrievedAt": datetime.now(timezone.utc).isoformat(),
            "linkStatus": "unchecked",
        }
        items.append(
            {"source": source, "reason": "东方财富公开研报目录；按日期检索，正文和质量待核验。"}
        )
    return sorted(items, key=lambda x: x["source"]["published"], reverse=True)


async def statements(ticker: str, as_of: str) -> dict:
    """Return raw Eastmoney financial rows disclosed by as_of, preserving original fields."""
    date.fromisoformat(as_of)
    if not re.fullmatch(r"\d{6}", ticker):
        raise ValueError("请输入六位 A 股代码")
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
        raise ValueError("无法确定证券交易所")
    symbol = market + ticker
    names = {"balance_sheet": "zcfzb", "income_statement": "lrb", "cash_flow": "xjllb"}
    root = "https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/"
    async with httpx.AsyncClient(timeout=20) as client:
        try:
            response = await client.get(
                root + "Index", params={"type": "web", "code": symbol.lower()}
            )
            response.raise_for_status()
            tag = BeautifulSoup(response.text, "html.parser").find(id="hidctype")
            if not tag or not tag.get("value"):
                raise ValueError("无法获取公司类型")
            company_type = tag["value"]
        except (httpx.HTTPError, ValueError):
            return {
                "provider": "东方财富公开财务接口",
                "ticker": ticker,
                "as_of": as_of,
                "statements": {
                    n: {"status": "error", "records": [], "reason": "无法获取公司类型"}
                    for n in names
                },
            }

        async def one(prefix):
            try:
                common = {"companyType": company_type, "reportDateType": "0", "code": symbol}
                response = await client.get(root + prefix + "DateAjaxNew", params=common)
                response.raise_for_status()
                dates = [
                    str(x["REPORT_DATE"])[:10]
                    for x in response.json().get("data", [])
                    if x.get("REPORT_DATE") and str(x["REPORT_DATE"])[:10] <= as_of
                ]
                records = []
                for offset in range(0, min(len(dates), 50), 5):
                    response = await client.get(
                        root + prefix + "AjaxNew",
                        params={
                            **common,
                            "reportType": "1",
                            "dates": ",".join(dates[offset : offset + 5]),
                        },
                    )
                    response.raise_for_status()
                    rows = response.json().get("data")
                    if not isinstance(rows, list):
                        raise ValueError("财务接口返回格式异常")
                    for row in rows:
                        notice, updated = (
                            str(row.get("NOTICE_DATE") or "")[:10],
                            str(row.get("UPDATE_DATE") or "")[:10],
                        )
                        if (
                            notice
                            and notice <= as_of
                            and ("UPDATE_DATE" not in row or (updated and updated <= as_of))
                        ):
                            records.append(row)
                    if len(records) >= 4:
                        break
                records.sort(key=lambda row: str(row.get("REPORT_DATE") or ""), reverse=True)
                return {
                    "status": "ok" if records else "empty",
                    "records": records[:4],
                    "reason": None,
                }
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                return {
                    "status": "error",
                    "records": [],
                    "reason": "东方财富财务接口不可用或格式异常",
                }

        values = await asyncio.gather(*(one(prefix) for prefix in names.values()))
    return {
        "provider": "东方财富公开财务接口",
        "ticker": ticker,
        "as_of": as_of,
        "currency_note": "以数据源 CURRENCY 与公告原文为准",
        "statements": dict(zip(names, values)),
    }
