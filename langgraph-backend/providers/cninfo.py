"""CNINFO public A-share disclosure catalog. Keep filings separate from broker research."""

import asyncio
import re
from datetime import date, datetime, timedelta, timezone

import httpx

BASE = "https://www.cninfo.com.cn/new/"
CATEGORIES = (
    "category_ndbg_szsh",
    "category_bndbg_szsh",
    "category_yjdbg_szsh",
    "category_sjdbg_szsh",
    "",
)
PERIODS = {"年度": "12-31", "半年度": "06-30", "第一季度": "03-31", "第三季度": "09-30"}
REPORT = re.compile(
    r"(20\d\d)年?(半年度|年度|第一季度|第三季度)报告(?:[（(](?:修订|更新|更正).*?[）)])?$"
)
PDF = re.compile(r"finalpage/(\d{4}-\d{2}-\d{2})/(\d+)\.pdf", re.I)
IMPORTANT = re.compile(
    "回购|股权|股东增持|减持|关联交易|任免|辞职|聘任|担保|投产|投资建设|业绩预告|重大合同|更正"
)


def select(rows, ticker, cutoff):
    reports, news = {}, {}
    for row in rows:
        path = row.get("adjunctUrl") or ""
        match = PDF.fullmatch(path)
        if not match or row.get("secCode") != ticker or str(row.get("announcementId")) != match[2]:
            continue
        try:
            published = date.fromisoformat(match[1])
        except ValueError:
            continue
        if published > cutoff:
            continue
        title = re.sub(r"<[^>]+>|\s+", "", row.get("announcementTitle") or "")
        report = REPORT.search(title)
        if report:
            period = f"{report[1]}-{PERIODS[report[2]]}"
            if period > published.isoformat():
                continue
            kind = "annual" if report[2] == "年度" else "interim"
        elif IMPORTANT.search(title) and (cutoff - published).days <= 365:
            period, kind = None, "announcement"
        else:
            continue
        src = dict(
            sourceId="cninfo-" + match[2],
            ticker=ticker,
            title=title,
            publisher=row.get("secName"),
            kind="financial-report" if report else "announcement",
            filing_type=kind,
            report_period=period,
            published=published.isoformat(),
            url="https://static.cninfo.com.cn/" + path,
            retrievedAt=datetime.now(timezone.utc).isoformat(),
        )
        bucket = reports if report else news
        key = period or title
        if key not in bucket or (src["published"], src["sourceId"]) > (
            bucket[key]["published"],
            bucket[key]["sourceId"],
        ):
            bucket[key] = src
    ordered = sorted(reports.values(), key=lambda s: s["report_period"], reverse=True)
    annual = [s for s in ordered if s["filing_type"] == "annual"][:3]
    interim = [s for s in ordered if s["filing_type"] == "interim"][:3]
    events = sorted(news.values(), key=lambda s: s["published"], reverse=True)[:5]
    return [
        dict(source=s, reason="巨潮资讯上市公司披露，按原文页码核对，公告日不等于生效日。")
        for s in annual[:1] + interim[:1] + events[:1] + annual[1:] + interim[1:] + events[1:]
    ]


async def filings(ticker, as_of):
    cutoff = date.fromisoformat(as_of)
    failed = 0
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=10) as client:
            stocks = (
                (await client.get("data/szse_stock.json")).raise_for_status().json()["stockList"]
            )
            org = next(s["orgId"] for s in stocks if s["code"] == ticker and s["category"] == "A股")

            async def query(category):
                params = dict(
                    stock=f"{ticker},{org}",
                    column="sse" if ticker.startswith("6") else "szse",
                    tabName="fulltext",
                    pageNum=1,
                    pageSize=30,
                    category=category,
                    seDate=f"{cutoff - timedelta(days=1461)}~{cutoff}",
                )
                response = await client.post("hisAnnouncement/query", data=params)
                return response.raise_for_status().json()["announcements"] or []

            groups = await asyncio.gather(*(query(c) for c in CATEGORIES), return_exceptions=True)
            failed = sum(not isinstance(g, list) for g in groups)
            items = select([r for g in groups if isinstance(g, list) for r in g], ticker, cutoff)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, StopIteration):
        items, failed = [], len(CATEGORIES)
    status = ("partial" if items else "error") if failed else ("ok" if items else "empty")
    return items, dict(
        source="巨潮资讯",
        status=status,
        count=len(items),
        message=f"已筛选 {len(items)} 份定期报告及重要公告，{failed} 路查询失败。",
    )
