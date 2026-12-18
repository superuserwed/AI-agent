import { NextResponse } from "next/server";

export async function POST(request: Request) {
  const base = process.env.RESEARCH_ADAPTER_BASE_URL;
  if (!base) return NextResponse.json({ error: "请先配置研究服务地址。" }, { status: 503 });
  try {
    const response = await fetch(`${base.replace(/\/+$/, "")}/research/run-stream`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(await request.json()),
      signal: request.signal, cache: "no-store", redirect: "error",
    });
    if (!response.ok || !response.body) return NextResponse.json({ error: "研究服务无法启动任务。" }, { status: response.status || 502 });
    return new Response(response.body, { headers: { "Content-Type": "application/x-ndjson; charset=utf-8", "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no" } });
  } catch {
    return NextResponse.json({ error: "无法连接研究服务，请确认服务已启动。" }, { status: 503 });
  }
}
