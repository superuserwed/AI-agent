import { NextResponse } from "next/server";

export async function POST(request: Request) {
  const base = process.env.RESEARCH_ADAPTER_BASE_URL;
  if (!base) return NextResponse.json({ error: "研究服务尚未配置。" }, { status: 503 });
  try {
    const response = await fetch(`${base.replace(/\/+$/, "")}/research/export-word`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(await request.json()), signal: AbortSignal.timeout(30000), redirect: "error" });
    if (!response.ok) return NextResponse.json({ error: "Word 导出失败，请重试。" }, { status: response.status });
    const headers = new Headers({ "Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "Content-Disposition": response.headers.get("Content-Disposition") ?? "attachment; filename=research.docx" });
    const audit = response.headers.get("X-Skill24-Audit");
    if (audit) headers.set("X-Skill24-Audit", audit);
    return new Response(await response.arrayBuffer(), { headers });
  } catch { return NextResponse.json({ error: "无法连接研究服务。" }, { status: 503 }); }
}
