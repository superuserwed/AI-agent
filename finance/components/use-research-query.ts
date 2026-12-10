"use client";
import { useEffect, useState } from "react";
import type { ResearchOperations } from "@/lib/research-api";
import { requestResearch } from "@/lib/research-request";

export function useResearchQuery<K extends keyof ResearchOperations>(
  operation: K, input: ResearchOperations[K]["input"] | null, delay = 0,
  onResult?: (data: ResearchOperations[K]["output"]) => void,
) {
  const body = input === null ? null : JSON.stringify(input);
  const [revision, setRevision] = useState(0);
  const key = JSON.stringify([operation, body, revision]);
  const [result, setResult] = useState<{
    key: string; data?: ResearchOperations[K]["output"]; error?: string;
  } | null>(null);
  if (result && result.key !== key) setResult(null);
  useEffect(() => {
    if (body === null) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const data = await requestResearch(operation, JSON.parse(body), controller.signal);
        if (controller.signal.aborted) return;
        onResult?.(data);
        setResult({ key, data });
      } catch (error) {
        if (!controller.signal.aborted)
          setResult({ key, error: error instanceof Error ? error.message : "请求失败。" });
      }
    }, delay);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [operation, body, delay, key, onResult]);
  const current = body !== null && result?.key === key ? result : null;
  return { data: current?.data, error: current?.error, loading: body !== null && !current,
    retry: () => setRevision(n => n + 1) };
}
