import type { DraftSection, Source } from "./research-api";

export type ResearchDraft = {
  title: string;
  ticker: string;
  chapters: (DraftSection & { depth: "简洁" | "深度" })[];
  sources: Source[];
  missing: string[];
  notes: Map<string, string[]>;
};
// Keep report text literal when a user supplies Markdown or HTML in a source field.
function literal(value: string) {
  return value.replace(/[\r\n]+/g, " ").replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/([\\`*_{}\[\]()#+!|~])/g, "\\$1");
}

export function draftMarkdown(draft: ResearchDraft) {
  const lines = ["# " + literal(draft.title), "", literal(draft.ticker), ""];
  const cite = new Map(draft.sources.map((source, i) => [source.sourceId, i + 1]));
  function writeSection(section: DraftSection, number: string, level: number) {
    lines.push("#".repeat(level) + " " + number + " " + literal(section.title), "");
    if ("depth" in section) lines.push("研究深度：" + section.depth, "");
    for (const p of section.paragraphs) {
      const refs = p.sourceIds.map(id => {
        const n = cite.get(id);
        return n === undefined ? "" : "[〔" + n + "〕](#source-" + n + ")";
      }).join("");
      lines.push(literal(p.text) + refs + (p.reviewReason ? "（" + literal(p.reviewReason) + "）" : ""), "");
    }
    section.subsections?.forEach((sub, i) => writeSection(sub, number + "." + (i + 1), level + 1));
  }
  draft.chapters.forEach((section, i) => writeSection(section, String(i + 1), 2));
  lines.push("## 材料与核验", "");
  draft.sources.forEach((s, i) => {
    lines.push('<a id="source-' + (i + 1) + '"></a>', "", "[" + (i + 1) + "] " + [s.title, s.kind, s.published, s.publisher, s.url, s.fileId, ...(draft.notes.get(s.sourceId) ?? [])].filter((v): v is string => Boolean(v)).map(literal).join(" · "), "");
  });
  if (draft.missing.length) lines.push("待补字段：" + draft.missing.map(literal).join("、"), "");
  return lines.join("\n");
}
