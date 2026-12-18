"""Convert returned A-share financial records into traceable writing evidence."""

import hashlib
import json
import math

FIELDS = {
    "balance_sheet": (
        "资产负债表",
        {
            "TOTAL_ASSETS": "资产总额",
            "TOTAL_LIABILITIES": "负债总额",
            "TOTAL_EQUITY": "所有者权益合计",
            "MONETARYFUNDS": "货币资金",
        },
    ),
    "income_statement": (
        "利润表",
        {
            "OPERATE_INCOME": "营业收入",
            "OPERATE_COST": "营业成本",
            "PARENT_NETPROFIT": "归母净利润",
            "NETPROFIT": "净利润",
        },
    ),
    "cash_flow": (
        "现金流量表",
        {
            "NETCASH_OPERATE": "经营活动现金流净额",
            "NETCASH_INVEST": "投资活动现金流净额",
            "NETCASH_FINANCE": "筹资活动现金流净额",
        },
    ),
}


def financial_evidence(ticker, financials):
    # Only Eastmoney rows with known monetary-unit semantics are supported here.
    if financials.get("provider") != "东方财富公开财务接口":
        return [], []
    materials = []
    evidence = []
    for key, (name, fields) in FIELDS.items():
        group = financials.get("statements", {}).get(key, {})
        if group.get("status") != "ok":
            continue
        source_id = "fin-" + hashlib.sha256(f"{ticker}|eastmoney|{key}".encode()).hexdigest()[:20]
        records = []
        for row in group.get("records", []):
            vals = {
                label: row.get(field)
                for field, label in fields.items()
                if isinstance(row.get(field), (int, float))
                and not isinstance(row.get(field), bool)
                and math.isfinite(row.get(field))
            }
            if not vals or not row.get("REPORT_DATE"):
                continue
            data = {
                "报告期": str(row["REPORT_DATE"])[:10],
                "公告日期": str(row.get("NOTICE_DATE") or "")[:10],
                "更新日期": str(row.get("UPDATE_DATE") or "")[:10],
                "币种": row.get("CURRENCY") or "未知",
                "数值单位": "元",
                "口径": "资产负债表为时点值；利润表和现金流量表为报告期累计值",
                "数据": vals,
            }
            records.append(data)
        if not records:
            continue
        materials.append(
            {
                "source": {
                    "sourceId": source_id,
                    "ticker": ticker,
                    "kind": "financial-report",
                    "title": f"{ticker} {name}原始财务数据",
                    "publisher": "东方财富公开财务接口",
                    "published": None,
                    "url": None,
                },
                "reason": "财务接口原始记录，不是券商研报；需对照公告核验。",
            }
        )
        for i, record in enumerate(records, 1):
            evidence.append(
                {
                    "sourceId": source_id,
                    "title": f"{name}原始财务数据",
                    "page": i,
                    "text": json.dumps(record, ensure_ascii=False),
                    "location_type": "financial_record",
                    "publisher": "东方财富公开财务接口",
                    "report_period": record["报告期"],
                    "updated_at": record["更新日期"],
                    "published": record["公告日期"],
                    "ticker": ticker,
                }
            )
    return materials, evidence
