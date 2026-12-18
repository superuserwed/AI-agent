"""Validate Bocha leads against a narrowly supported public report site."""

import hashlib
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup


async def validate_leads(leads, ticker, as_of, existing):
    accepted, rejected = [], []
    seen = {m.get("source", {}).get("url") for m in existing}
    async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
        for lead in leads[:10]:
            url = lead.get("url", "")
            p = urlsplit(url)
            if (
                p.scheme == "https"
                and p.hostname == "data.cfi.cn"
                and p.path == f"/ybyl/1006/{ticker}.html"
                and not p.query
            ):
                try:
                    response = await client.get(url)
                    response.raise_for_status()
                    if len(response.content) > 2 * 1024 * 1024:
                        raise ValueError("目录过大")
                    soup = BeautifulSoup(response.content, "html.parser")
                    for a in soup.select('a[href^="/ybdata.aspx?id="]'):
                        href = a.get("href", "")
                        if not re.fullmatch(r"/ybdata\.aspx\?id=\d+", href):
                            continue
                        cells = a.find_parent("tr").find_all("td") if a.find_parent("tr") else []
                        if len(cells) < 4:
                            continue
                        published, publisher, title = (
                            cells[0].get_text(strip=True),
                            cells[2].get_text(strip=True),
                            a.get_text(" ", strip=True),
                        )
                        try:
                            day = date.fromisoformat(published)
                            upper = date.fromisoformat(as_of)
                        except ValueError:
                            continue
                        if (
                            ticker not in title
                            or not publisher
                            or not upper - timedelta(days=365) <= day <= upper
                        ):
                            continue
                        detail = "https://data.cfi.cn" + href
                        if detail in seen:
                            continue
                        seen.add(detail)
                        page = await client.get(detail)
                        page.raise_for_status()
                        if len(page.content) > 2 * 1024 * 1024:
                            continue
                        body = BeautifulSoup(page.content, "html.parser")
                        article = body.select_one('div[style*="word-break:break-all"]')
                        if (
                            not article
                            or len(article.get_text(" ", strip=True)) < 200
                            or ticker not in body.get_text(" ", strip=True)[:500]
                        ):
                            continue
                        source = {
                            "sourceId": "cfi-" + hashlib.sha256(detail.encode()).hexdigest()[:20],
                            "ticker": ticker,
                            "kind": "research-report",
                            "title": title,
                            "publisher": publisher,
                            "published": day.isoformat(),
                            "url": detail,
                            "retrievedAt": datetime.now(timezone.utc).isoformat(),
                            "linkStatus": "validated_metadata",
                        }
                        accepted.append(
                            {
                                "source": source,
                                "reason": "博查发现中财网研报目录，已核验标的、日期、机构和详情页正文；需进一步复核。",
                            }
                        )
                        if len(accepted) >= 6:
                            break
                except Exception:
                    rejected.append({"url": url, "reason": "中财网目录或详情页读取失败"})
                continue
            if (
                p.scheme != "https"
                or p.hostname != "stock.finance.sina.com.cn"
                or not p.path.startswith("/stock/go.php/vReport_Show/")
                or p.username
                or p.password
                or p.port not in (None, 443)
            ):
                rejected.append({"url": url, "reason": "非支持的新浪研报详情页，暂未核验"})
                continue
            if url in seen:
                rejected.append({"url": url, "reason": "链接已存在"})
                continue
            seen.add(url)
            try:
                response = await client.get(url)
                response.raise_for_status()
                if len(response.content) > 2 * 1024 * 1024:
                    raise ValueError("页面过大")
                soup = BeautifulSoup(response.content, "html.parser")
                root = soup.select_one(".content")
                article = soup.select_one(".blk_container")
                if not root or not article:
                    raise ValueError("缺少研报正文")
                title = root.select_one("h1").get_text(" ", strip=True)
                info = root.select_one(".creab").get_text(" ", strip=True)
                pub = re.search(r"机构：\s*(.+?)\s+研究员：", info)
                published = re.search(r"日期：\s*(\d{4}-\d{2}-\d{2})", info)
                if ticker not in title or "类别：公司" not in info:
                    raise ValueError("公司代码或类别不匹配")
                if not pub or not published or not pub.group(1).strip():
                    raise ValueError("缺少机构或日期")
                day = date.fromisoformat(published.group(1))
                upper = date.fromisoformat(as_of)
                if not upper - timedelta(days=365) <= day <= upper:
                    raise ValueError("日期不在近一年窗口")
                if len(article.get_text(" ", strip=True)) < 200:
                    raise ValueError("正文过短")
                source = {
                    "sourceId": "sina-" + hashlib.sha256(url.encode()).hexdigest()[:20],
                    "ticker": ticker,
                    "kind": "research-report",
                    "title": title,
                    "publisher": pub.group(1).strip(),
                    "published": day.isoformat(),
                    "url": url,
                    "retrievedAt": datetime.now(timezone.utc).isoformat(),
                    "linkStatus": "validated_metadata",
                }
                accepted.append(
                    {
                        "source": source,
                        "reason": "博查搜索发现，新浪研报页面元数据及正文已初步核验；需继续复核。",
                    }
                )
            except Exception as exc:
                rejected.append({"url": url, "reason": str(exc)[:100] or "页面访问失败"})
    return accepted, rejected
