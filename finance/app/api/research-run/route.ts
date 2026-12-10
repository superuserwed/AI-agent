import { NextResponse } from "next/server";

export async function POST(request: Request) {
  const base = process.env.RESEARCH_ADAPTER_BASE_URL;
  if (!base) return NextResponse.json({ error: "请先配置研究服务地址。" }, { status: 503 });
  try {
    const body = await request.json();
    const response = await fetch(`${base.replace(/\/+$/, "")}/research/run`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      signal: AbortSignal.timeout(180000), cache: "no-store", redirect: "error",
    });
    const result = await response.json();
    const detail = result.detail;
    return NextResponse.json(response.ok ? result : { error: typeof detail === "string" ? detail : detail?.message ?? "研究服务请求失败。", events: detail?.events ?? [] }, { status: response.status });
  } catch {
    return NextResponse.json({ error: "无法连接研究服务，请确认服务已启动。" }, { status: 503 });
  }
}
