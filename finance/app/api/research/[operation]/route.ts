import { validInput, validOutput, type Operation } from "@/lib/research-validation";

const operations: Operation[] = ["companies", "materials", "integrate", "draft", "followup"];
function failure(status: number, code: string, message: string) {
  return Response.json({ error: { code, message } }, { status });
}
export async function POST(request: Request, context: { params: Promise<{ operation: string }> }) {
  const { operation } = await context.params;
  const op = operations.find(candidate => candidate === operation);
  if (!op) return failure(404, "UNKNOWN_OPERATION", "接口不存在。");
  const input: unknown = await request.json().catch(() => null);
  if (!validInput(op, input)) return failure(400, "INVALID_INPUT", "请求字段、日期或来源引用无效。");
  const base = process.env.RESEARCH_ADAPTER_BASE_URL;
  if (!base) return failure(501, "NOT_CONFIGURED", "研究服务尚未配置，请联系接口负责人。");
  const timeout = AbortSignal.timeout(60000);
  try {
    const headers = new Headers({ "Content-Type": "application/json" });
    if (process.env.RESEARCH_ADAPTER_TOKEN)
      headers.set("Authorization", "Bearer " + process.env.RESEARCH_ADAPTER_TOKEN);
    const response = await fetch(base.replace(/\/+$/, "") + "/" + op, {
      method: "POST", headers, body: JSON.stringify(input), cache: "no-store", redirect: "error",
      signal: AbortSignal.any([request.signal, timeout]),
    });
    if (!response.ok) {
      if (response.status === 504) return failure(504, "TIMEOUT", "研究服务响应超时，请重试。");
      if ([429, 503].includes(response.status)) return failure(503, "UNAVAILABLE", "研究服务繁忙或不可用，请重试。");
      return failure(502, "UPSTREAM_ERROR", "上游服务未能完成请求，请核对接口配置。");
    }
    const data: unknown = await response.json();
    if (!validOutput(op, input, data)) return failure(502, "INVALID_OUTPUT", "接口返回的数据结构、章节或来源引用无效。");
    return Response.json(data);
  } catch (error) {
    if (timeout.aborted) return failure(504, "TIMEOUT", "研究服务响应超时，请重试。");
    if (error instanceof SyntaxError) return failure(502, "INVALID_OUTPUT", "接口未返回有效 JSON。");
    return failure(503, "UNAVAILABLE", "无法连接研究服务，请稍后重试。");
  }
}
