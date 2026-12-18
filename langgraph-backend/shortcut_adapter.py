"""Read-only Skill 2.4 Shortcut prerequisite probe; never logs in or runs a model."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from skills import skill_root


def check_shortcut():
    local_bin = Path(__file__).resolve().parent / ".shortcut" / "node_modules" / ".bin"
    candidates = []
    try:
        candidates = (
            subprocess.run(
                ["where.exe", "node"], capture_output=True, text=True, timeout=5
            ).stdout.splitlines()
            if os.name == "nt"
            else [shutil.which("node") or ""]
        )
    except (OSError, subprocess.TimeoutExpired):
        pass
    valid = []
    for item in candidates:
        p = Path(item.strip())
        if not p.is_file():
            continue
        try:
            version = (
                subprocess.run([str(p), "--version"], capture_output=True, text=True, timeout=5)
                .stdout.strip()
                .lstrip("v")
                .split(".")
            )
            if (int(version[0]), int(version[1])) >= (22, 12):
                valid.append((p, version))
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            continue
    if not valid:
        return {
            "status": "unavailable",
            "message": "未找到 Node 22.12 或更新版本",
            "auth": "unverified",
            "model": "not_built",
        }
    env = os.environ.copy()
    env["PATH"] = (
        str(valid[0][0].parent) + os.pathsep + str(local_bin) + os.pathsep + env.get("PATH", "")
    )
    script = skill_root("2.4").parent / "scripts" / "shortcut_model.py"
    if not script.exists():
        return {
            "status": "unavailable",
            "message": "Skill 2.4 缺少 Shortcut 探测脚本",
            "auth": "unverified",
            "model": "not_built",
        }
    try:
        p = subprocess.run(
            [sys.executable, "-X", "utf8", str(script), "check"],
            capture_output=True,
            text=True,
            encoding="utf8",
            errors="replace",
            timeout=40,
            env=env,
        )
        return {
            "status": "ready_to_check_login" if p.returncode == 0 else "unavailable",
            "message": "Node 和 Shortcut CLI 条件探测通过；账号及 Excel 权限尚未验证"
            if p.returncode == 0
            else "Shortcut CLI 条件探测未通过",
            "auth": "unverified",
            "model": "not_built",
        }
    except (OSError, subprocess.TimeoutExpired):
        return {
            "status": "unavailable",
            "message": "Shortcut 条件探测失败或超时",
            "auth": "unverified",
            "model": "not_built",
        }
