"""Search available report catalogs and return per-provider diagnostics."""

import asyncio
import hashlib
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from providers.eastmoney_provider import reports as eastmoney_reports

SINA_URL = "https://stock.finance.sina.com.cn/stock/go.php/vReport_List/kind/search/index.phtml"


async def sina_reports(ticker: str, as_of: str) -> tuple[list[dict], dict]:
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        response = await client.get(SINA_URL, params={"symbol": ticker, "t1": "all"})
        response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    upper = date.fromisoformat(as_of)
    lower = upper - timedelta(days=365)
    records, dates = [], []
    now = datetime.now(timezone.utc).isoformat()
    for row in soup.select("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) < 5:
            continue
        link = cells[1].find("a", href=True)
        try:
            published = date.fromisoformat(cells[3].get_text(strip=True))
        except ValueError:
            continue
        title = cells[1].get_text(" ", strip=True)
        if not link or ticker not in title:
            continue
        dates.append(published)
        if not lower <= published <= upper:
            continue
        url = urljoin(SINA_URL, link["href"])
        if not url.startswith("https://stock.finance.sina.com.cn/"):
            continue
        source_id = "sina-" + hashlib.sha256(url.encode()).hexdigest()[:20]
        source = {
            "sourceId": source_id,
            "ticker": ticker,
            "kind": "research-report",
            "title": title,
            "publisher": cells[4].get_text(" ", strip=True) or None,
            "published": published.isoformat(),
            "url": url,
            "fileId": None,
            "retrievedAt": now,
            "linkStatus": "unchecked",
        }
        records.append(
            {
                "source": source,
                "reason": "新浪财经券商研报目录，近一年内发布；页面内容与原始出处待核验。",
            }
        )
    records.sort(key=lambda item: item["source"]["published"], reverse=True)
    return records[:8], {
        "source": "新浪财经",
        "status": "ok" if records else "empty",
        "count": len(records[:8]),
        "latest": max(dates).isoformat() if dates else None,
        "message": "当前页面近一年研报查询完成"
        if dates
        else "页面未识别到符合格式的研报记录，可能无结果或页面结构变化",
    }


async def find_reports(ticker: str, as_of: str) -> tuple[list[dict], list[dict]]:
    results = await asyncio.gather(
        eastmoney_reports(ticker, as_of), sina_reports(ticker, as_of), return_exceptions=True
    )
    combined, diagnostics = [], []
    east, sina = results
    if isinstance(east, BaseException):
        diagnostics.append(
            {
                "source": "东方财富公开研报接口",
                "status": "error",
                "count": 0,
                "message": "检索失败，请稍后重试",
            }
        )
    else:
        combined.extend(east)
        diagnostics.append(
            {
                "source": "东方财富公开研报接口",
                "status": "ok" if east else "empty",
                "count": len(east),
                "message": "直接检索近一年个股研报目录",
            }
        )
    if isinstance(sina, BaseException):
        diagnostics.append(
            {"source": "新浪财经", "status": "error", "count": 0, "message": "检索失败，请稍后重试"}
        )
    else:
        items, info = sina
        existing = {x["source"]["title"] for x in combined}
        combined.extend(item for item in items if item["source"]["title"] not in existing)
        diagnostics.append(info)
    diagnostics.extend(
        [
            {
                "source": "Choice",
                "status": "not_configured",
                "count": 0,
                "message": "等待确认学校试用是否包含量化 API 和研报权限",
            },
            {
                "source": "Tushare",
                "status": "not_configured",
                "count": 0,
                "message": "券商研报接口需要单独开通权限，当前未配置",
            },
            {
                "source": "Yahoo Finance",
                "status": "not_available",
                "count": 0,
                "message": "免费分析师评级接口不是 A 股券商研报目录，未当作研报检索",
            },
        ]
    )
    combined.sort(key=lambda x: x["source"].get("published") or "", reverse=True)
    return combined, diagnostics
