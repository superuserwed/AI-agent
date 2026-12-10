"""Read bounded excerpts from selected Eastmoney PDFs; retain page locations."""
import asyncio
import io
import os
from pathlib import Path
from urllib.parse import urlparse

import httpx
from pypdf import PdfReader

MAX_BYTES = 12 * 1024 * 1024


async def browser_pdf(url: str) -> bytes:
    """Use a normal installed browser when the public PDF endpoint returns a script."""
    from playwright.async_api import async_playwright
    default = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe"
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


def extract_pages(content: bytes) -> list[dict]:
    reader = PdfReader(io.BytesIO(content))
    pages = []
    for index, page in enumerate(reader.pages[:8]):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append({"page": index + 1, "text": text[:4000]})
    return pages


async def read_reports(materials: list[dict]) -> tuple[list[dict], list[dict]]:
    excerpts, failures = [], []
    async with httpx.AsyncClient(timeout=25, follow_redirects=False) as client:
        for item in materials[:3]:
            source = item["source"]
            url = source.get("url") or ""
            if urlparse(url).scheme != "https" or urlparse(url).hostname != "pdf.dfcfw.com":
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
                    content = await browser_pdf(url)
                pages = await asyncio.to_thread(extract_pages, bytes(content))
                if not pages:
                    raise ValueError("未提取到文本")
                excerpts.extend({"sourceId": source["sourceId"], "title": source["title"], **page} for page in pages)
            except Exception:
                failures.append({"sourceId": source["sourceId"], "reason": "PDF 无法读取或解析"})
    return excerpts, failures
