import type { ResearchOperations } from "./research-api";

export async function requestResearch<K extends keyof ResearchOperations>(
  operation: K, input: ResearchOperations[K]["input"], signal: AbortSignal,
): Promise<ResearchOperations[K]["output"]> {
  const response = await fetch("/api/research/" + operation, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input), signal, cache: "no-store",
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.message || "研究服务暂不可用。");
  return body;
}
