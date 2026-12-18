"""Skill 2.4 working ledgers and honest DOCX gate verification."""

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from skills import skill_root

PATTERN = re.compile(r"\[((?:akshare|sec|sina|cfi|fin|cninfo)-[a-zA-Z0-9]+):p?(\d+)\]", re.I)


def scaffold(ticker, company, as_of, materials, drafts=None, evidence=None):
    """Create empty, task-specific ledgers; unverified quotations stay blank."""
    registry = {
        "meta": {
            "ticker": ticker,
            "name": company,
            "report_type": "公司深度",
            "t0_data_cutoff": as_of,
            "report_date": as_of,
        },
        "vars": {},
        "attribution": [],
        "model": {},
    }
    by_id = {x.get("source", {}).get("sourceId"): x.get("source", {}) for x in materials}
    pages = {(e.get("sourceId"), str(e.get("page"))) for e in (evidence or [])}
    selected = []
    for draft in drafts or []:
        for source_id, page in PATTERN.findall(draft.get("text", "")):
            if source_id in by_id and (source_id, page) in pages and source_id not in selected:
                selected.append(source_id)
    sources = {}
    for index, source_id in enumerate(selected, 1):
        s = by_id[source_id]
        sources[f"S{index}"] = {
            "type": "券商研报"
            if s.get("kind") == "research-report"
            else "公司披露"
            if source_id.startswith("cninfo-")
            else "来源待核验",
            "title": s.get("title") or "",
            "doc_no": "",
            "date": s.get("published") or "",
            "level": "L5" if s.get("kind") == "research-report" else "",
            "locator": "",
            "quote": "",
            "url": s.get("url") or "",
            "cited_at": [],
            "note": "逐句引文和页码尚未核验",
        }
    return registry, {"sources": sources}


def validate(docx_bytes, registry, sources):
    script = skill_root("2.4").parent / "scripts" / "validate_report.py"
    if not script.is_file():
        return {
            "status": "not_run",
            "blocker": [],
            "warn": [{"code": "AUDIT", "msg": "找不到 Skill 2.4 门禁脚本"}],
        }
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        doc = root / "report.docx"
        reg = root / "registry.yaml"
        src = root / "sources.yaml"
        out = root / "result.json"
        doc.write_bytes(docx_bytes)
        reg.write_text(
            yaml.safe_dump(registry, allow_unicode=True, sort_keys=False), encoding="utf8"
        )
        src.write_text(
            yaml.safe_dump(sources, allow_unicode=True, sort_keys=False), encoding="utf8"
        )
        try:
            run = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(script),
                    str(doc),
                    "--registry",
                    str(reg),
                    "--sources",
                    str(src),
                    "--strict",
                    "--json",
                    str(out),
                ],
                capture_output=True,
                text=True,
                encoding="utf8",
                errors="replace",
                timeout=60,
            )
            if not out.exists():
                return {
                    "status": "not_run",
                    "blocker": [],
                    "warn": [{"code": "AUDIT", "msg": f"门禁执行失败（退出码 {run.returncode}）"}],
                }
            result = json.loads(out.read_text(encoding="utf8"))
            return {
                "status": "passed"
                if run.returncode == 0 and not result.get("blocker") and not result.get("warn")
                else "blocked",
                "blocker": result.get("blocker", []),
                "warn": result.get("warn", []),
            }
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return {
                "status": "not_run",
                "blocker": [],
                "warn": [{"code": "AUDIT", "msg": "门禁执行失败或超时"}],
            }
