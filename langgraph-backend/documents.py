"""Read bounded excerpts from selected Eastmoney PDFs; retain page locations."""

import asyncio
import io
import os
from pathlib import Path
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from providers.cninfo import PDF as CNINFO_PDF
from pypdf import PdfReader

MAX_BYTES = 12 * 1024 * 1024


async def browser_pdf(url: str) -> bytes:
    """Use a normal installed browser when the public PDF endpoint returns a script."""
    from playwright.async_api import async_playwright

    default = (
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "Google/Chrome/Application/chrome.exe"
    )
    browser_path = os.environ.get("RESEARCH_BROWSER_PATH", str(default))
    if not Path(browser_path).is_file():
        raise RuntimeError("未找到 Chrome，请设置 RESEARCH_BROWSER_PATH")
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=browser_path, headless=True)
        try:
            context = await browser.new_context()
            page = await context.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            response = await context.request.get(url, timeout=25000, max_redirects=0)
            if not response.ok:
                raise ValueError("浏览器读取 PDF 失败")
            length = response.headers.get("content-length")
            if length and int(length) > MAX_BYTES:
                raise ValueError("PDF 超出大小限制")
            content = await response.body()
            if len(content) > MAX_BYTES or not content.lstrip().startswith(b"%PDF-"):
                raise ValueError("浏览器未获取到有效 PDF")
            return content
        finally:
            await browser.close()


def extract_pages(content: bytes) -> tuple[list[dict], list[int]]:
    reader = PdfReader(io.BytesIO(content))
    pages = []
    missing = []
    for index, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append({"page": index + 1, "text": text})
        else:
            missing.append(index + 1)
    return pages, missing


async def read_reports(materials: list[dict]) -> tuple[list[dict], list[dict]]:
    excerpts, failures = [], []
    async with httpx.AsyncClient(timeout=25, follow_redirects=False) as client:
        for item in materials[:3]:
            source = item["source"]
            url = source.get("url") or ""
            if (
                urlparse(url).scheme == "https"
                and urlparse(url).hostname == "data.cfi.cn"
                and urlparse(url).path == "/ybdata.aspx"
            ):
                try:
                    response = await client.get(url)
                    response.raise_for_status()
                    if len(response.content) > MAX_BYTES:
                        raise ValueError("网页超出大小限制")
                    soup = BeautifulSoup(response.content, "html.parser")
                    article = soup.select_one('div[style*="word-break:break-all"]')
                    text = article.get_text("\n", strip=True) if article else ""
                    if len(text) < 200:
                        raise ValueError("正文过短")
                    for index in range(0, len(text), 4000):
                        excerpts.append(
                            {
                                "sourceId": source["sourceId"],
                                "title": source["title"],
                                "page": index // 4000 + 1,
                                "text": text[index : index + 4000],
                                "location_type": "html_excerpt",
                            }
                        )
                except Exception:
                    failures.append(
                        {"sourceId": source["sourceId"], "reason": "中财网研报正文无法读取或解析"}
                    )
                continue
            if (
                urlparse(url).scheme == "https"
                and urlparse(url).hostname == "stock.finance.sina.com.cn"
                and urlparse(url).path.startswith("/stock/go.php/vReport_Show/")
            ):
                try:
                    response = await client.get(url)
                    response.raise_for_status()
                    if len(response.content) > MAX_BYTES:
                        raise ValueError("网页超出大小限制")
                    soup = BeautifulSoup(response.content, "html.parser")
                    article = soup.select_one(".blk_container")
                    text = article.get_text("\n", strip=True) if article else ""
                    if len(text) < 200:
                        raise ValueError("未识别到足够的研报文本")
                    for index in range(0, len(text), 4000):
                        excerpts.append(
                            {
                                "sourceId": source["sourceId"],
                                "title": source["title"],
                                "page": index // 4000 + 1,
                                "text": text[index : index + 4000],
                                "location_type": "html_excerpt",
                            }
                        )
                except Exception:
                    failures.append(
                        {"sourceId": source["sourceId"], "reason": "新浪研报网页正文无法读取或解析"}
                    )
                continue
            if (
                urlparse(url).scheme == "https"
                and urlparse(url).hostname == "www.sec.gov"
                and urlparse(url).path.startswith("/Archives/edgar/data/")
            ):
                try:
                    from providers.sec_provider import headers

                    async with client.stream("GET", url, headers=headers()) as response:
                        response.raise_for_status()
                        content = bytearray()
                        async for chunk in response.aiter_bytes():
                            content.extend(chunk)
                            if len(content) > MAX_BYTES:
                                raise ValueError("SEC 文件超出大小限制")
                    soup = BeautifulSoup(bytes(content), "html.parser")
                    for node in soup(["script", "style", "ix:header"]):
                        node.decompose()
                    text = soup.get_text(" ", strip=True)
                    if not text:
                        raise ValueError("未读取到 SEC 文本")
                    # For HTML sources, p1 identifies an excerpt, not a printed page number.
                    for index in range(0, len(text), 4000):
                        excerpts.append(
                            {
                                "sourceId": source["sourceId"],
                                "title": source["title"],
                                "page": index // 4000 + 1,
                                "text": text[index : index + 4000],
                                "location_type": "html_excerpt",
                            }
                        )
                except Exception:
                    failures.append(
                        {"sourceId": source["sourceId"], "reason": "SEC 文件无法读取或解析"}
                    )
                continue
            is_filing = url.startswith("https://static.cninfo.com.cn/") and CNINFO_PDF.fullmatch(
                urlparse(url).path[1:]
            )
            if not is_filing and (
                urlparse(url).scheme != "https" or urlparse(url).hostname != "pdf.dfcfw.com"
            ):
                failures.append({"sourceId": source["sourceId"], "reason": "缺少支持的 PDF 地址"})
                continue
            try:
                async with client.stream("GET", url) as response:
                    response.raise_for_status()
                    content = bytearray()
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > MAX_BYTES:
                            raise ValueError("PDF 超出大小限制")
                if not bytes(content).lstrip().startswith(b"%PDF-"):
                    if is_filing:
                        raise ValueError("巨潮未返回 PDF")
                    content = await browser_pdf(url)
                pages, missing = await asyncio.to_thread(extract_pages, bytes(content))
                if not pages:
                    raise ValueError("未提取到文本")
                excerpts.extend(
                    {"sourceId": source["sourceId"], "title": source["title"], **page}
                    for page in pages
                )
                if missing:
                    failures.append(
                        {
                            "sourceId": source["sourceId"],
                            "reason": f"PDF 有 {len(missing)} 页未提取到文字，可能需要 OCR；页码：{missing[:30]}",
                        }
                    )
            except Exception:
                failures.append({"sourceId": source["sourceId"], "reason": "PDF 无法读取或解析"})
    return excerpts, failures
