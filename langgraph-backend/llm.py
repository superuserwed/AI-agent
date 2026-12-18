"""Single async interface for graph nodes using DeepSeek's OpenAI-compatible API."""

import os
from pathlib import Path
from typing import Literal

import httpx

ModelTier = Literal["flash", "pro"]
MODELS = {"flash": "deepseek-flash", "pro": "deepseek-v4-pro"}


def api_key() -> str:
    key = os.getenv("DEEPSEEK_API_KEY")
    if key:
        return key
    path = Path(__file__).resolve().parent.parent / ".env.local"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("DEEPSEEK_API_KEY="):
                return line.partition("=")[2].strip()
    raise RuntimeError("请在环境变量或项目根目录 .env.local 中设置 DEEPSEEK_API_KEY")


async def generate_text(
    *,
    messages: list[dict[str, str]],
    tier: ModelTier = "flash",
    temperature: float = 0.3,
    max_tokens: int = 512,
    thinking: bool = False,
) -> str:
    """Generate text for an application node; credentials and transport stay here."""
    if tier not in MODELS:
        raise ValueError("模型档位必须是 flash 或 pro")
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            "https://api.deepseek.com/chat/completions",
            headers={"Authorization": f"Bearer {api_key()}"},
            json={
                "model": MODELS[tier],
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "thinking": {"type": "enabled" if thinking else "disabled"},
            },
        )
        response.raise_for_status()
        body = response.json()
    choice = body["choices"][0]
    if choice.get("finish_reason") == "length":
        raise RuntimeError("模型输出达到长度限制，请调整 max_tokens")
    content = choice["message"].get("content")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("模型未返回有效文本")
    return content


async def generate_with_tools(
    *, messages: list[dict], tools: list[dict], max_tokens: int = 4096, tool_choice: str = "auto"
) -> dict:
    """Return a model message, including tool calls, using the existing provider."""
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            "https://api.deepseek.com/chat/completions",
            headers={"Authorization": f"Bearer {api_key()}"},
            json={
                "model": MODELS["flash"],
                "messages": messages,
                "tools": tools,
                "tool_choice": tool_choice,
                "temperature": 0.3,
                "max_tokens": max_tokens,
                "thinking": {"type": "disabled"},
            },
        )
        response.raise_for_status()
        choice = response.json()["choices"][0]
    if choice.get("finish_reason") == "length":
        raise RuntimeError("模型输出达到长度限制")
    return choice["message"]
