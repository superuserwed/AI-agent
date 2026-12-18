"""SEC public company identity, filings and selected raw XBRL facts."""

import os
from datetime import datetime, timezone
from functools import lru_cache

import httpx


def headers():
    return {
        "User-Agent": os.getenv(
            "SEC_USER_AGENT", "ResearchMVP/1.0 https://github.com/superuserwed/AI-agent"
        ),
        "Accept": "application/json",
    }


@lru_cache(maxsize=1)
def company_index():
    response = httpx.get(
        "https://www.sec.gov/files/company_tickers.json", headers=headers(), timeout=20
    )
    response.raise_for_status()
    return response.json()


def resolve_us(ticker):
    for company in company_index().values():
        if company["ticker"].upper() == ticker.upper():
            return {
                "ticker": company["ticker"].upper(),
                "name": company["title"],
                "cik": str(company["cik_str"]).zfill(10),
            }
    return None


async def get_json(url):
    async with httpx.AsyncClient(headers=headers(), timeout=30) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.json()


async def filings(company, as_of):
    data = await get_json(f"https://data.sec.gov/submissions/CIK{company['cik']}.json")
    recent = data["filings"]["recent"]
    out = []
    for form, filed, accession, document in zip(
        recent["form"], recent["filingDate"], recent["accessionNumber"], recent["primaryDocument"]
    ):
        if form not in ("10-K", "10-Q", "20-F", "40-F") or filed > as_of:
            continue
        # The SEC public archive URL is an official filing, not a broker report.
        url = f"https://www.sec.gov/Archives/edgar/data/{int(company['cik'])}/{accession.replace('-', '')}/{document}"
        source = {
            "sourceId": "sec-" + accession.replace("-", ""),
            "ticker": company["ticker"],
            "kind": "financial-report",
            "title": f"{company['name']} {form} ({filed})",
            "publisher": "SEC EDGAR",
            "published": filed,
            "url": url,
            "fileId": None,
            "retrievedAt": datetime.now(timezone.utc).isoformat(),
            "linkStatus": "unchecked",
        }
        out.append(
            {"source": source, "reason": "SEC 公司法定披露文件，非券商研报；正文及具体口径需核验。"}
        )
        if len(out) == 6:
            break
    return out


TAGS = {
    "balance_sheet": ("Assets", "Liabilities", "StockholdersEquity"),
    "income_statement": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "NetIncomeLoss",
        "OperatingIncomeLoss",
    ),
    "cash_flow": (
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInInvestingActivities",
        "NetCashProvidedByUsedInFinancingActivities",
    ),
}


async def financials(company, as_of):
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{company['cik']}.json"
    try:
        data = await get_json(url)
        facts = data.get("facts", {}).get("us-gaap", {})
        statements = {}
        for name, tags in TAGS.items():
            records = []
            for tag in tags:
                for unit, values in facts.get(tag, {}).get("units", {}).items():
                    candidates = [
                        v
                        for v in values
                        if v.get("filed", "9999") <= as_of
                        and v.get("form") in ("10-K", "10-Q", "20-F", "40-F")
                    ]
                    candidates.sort(
                        key=lambda v: (v.get("end", ""), v.get("filed", "")), reverse=True
                    )
                    records.extend(
                        {"concept": tag, "unit": unit, **item} for item in candidates[:4]
                    )
            statements[name] = {
                "status": "ok" if records else "empty",
                "records": records,
                "reason": "SEC XBRL 原始科目事实，不是完整三表",
            }
        return {
            "provider": "SEC EDGAR XBRL",
            "ticker": company["ticker"],
            "as_of": as_of,
            "source_url": url,
            "currency_note": "按各条 unit 和原始申报核验",
            "statements": statements,
        }
    except (httpx.HTTPError, ValueError, KeyError):
        return {
            "provider": "SEC EDGAR XBRL",
            "ticker": company["ticker"],
            "as_of": as_of,
            "statements": {
                name: {"status": "error", "records": [], "reason": "SEC 数据不可用"}
                for name in TAGS
            },
        }
