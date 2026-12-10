import type { ResearchOperations } from "./research-api";

export type Operation = keyof ResearchOperations;
type Row = Record<string, unknown>;
const row = (v: unknown): v is Row => !!v && typeof v === "object" && !Array.isArray(v);
const string = (v: unknown): v is string => typeof v === "string";
const text = (v: unknown): v is string => string(v) && !!v.trim();
const nullable = (v: unknown) => v === null || string(v);
const list = (v: unknown, check: (v: unknown) => boolean) => Array.isArray(v) && v.every(check);
const unique = (values: unknown[]) => new Set(values).size === values.length;
const kind = (v: unknown) => v === "financial-report" || v === "research-report";
const date = (v: unknown) => {
  if (!string(v) || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return false;
  const time = Date.parse(v);
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === v;
};
const choices = (v: unknown) => Array.isArray(v) && v.length > 0 &&
  v.every(c => row(c) && text(c.title) && (c.depth === "brief" || c.depth === "deep")) &&
  unique(v.map(c => c.title));

function fact(v: unknown, ids: Set<unknown>) {
  return row(v) && text(v.field) && (string(v.value) || typeof v.value === "number") &&
    nullable(v.unit) && nullable(v.period) && nullable(v.basis) && ids.has(v.sourceId) &&
    string(v.locator) && string(v.excerpt);
}
function finding(v: unknown, ids: Set<unknown>) {
  return row(v) && text(v.text) && (v.status === "verified" || v.status === "needs-review") &&
    list(v.sourceIds, id => ids.has(id)) && (v.reviewReason === undefined || string(v.reviewReason)) &&
    (v.evidenceRefs === undefined || list(v.evidenceRefs, r => row(r) && ids.has(r.sourceId) && string(r.locator)));
}
function sections(v: unknown, ids: Set<unknown>, seen = new Set<string>()): boolean {
  return list(v, s => {
    if (!row(s) || !text(s.id) || seen.has(s.id) || !text(s.title)) return false;
    seen.add(s.id);
    return list(s.paragraphs, p => finding(p, ids)) &&
      (s.subsections === undefined || sections(s.subsections, ids, seen));
  });
}

export function validInput(op: Operation, v: unknown): v is Row {
  if (!row(v)) return false;
  if (op === "companies") return string(v.query);
  if (!text(v.ticker)) return false;
  if (op === "materials") return (v.kind === undefined || kind(v.kind)) &&
    (v.from === undefined || date(v.from)) && (v.until === undefined || date(v.until)) &&
    !(string(v.from) && string(v.until) && v.from > v.until);
  if (!Array.isArray(v.sourceIds) || !v.sourceIds.every(text) || !unique(v.sourceIds)) return false;
  const ids = new Set(v.sourceIds);
  if (op === "integrate") return (v.chapters === undefined || choices(v.chapters)) &&
    list(v.supplementalFacts, f => fact(f, ids));
  if (op === "draft") return choices(v.chapters) && list(v.facts, f => fact(f, ids)) &&
    (v.missing === undefined || list(v.missing, text)) &&
    (v.conflicts === undefined || list(v.conflicts, g => list(g, f => fact(f, ids))));
  return text(v.question) && sections(v.sections, ids);
}

export function validOutput(op: Operation, input: Row, v: unknown): boolean {
  const ids = new Set(Array.isArray(input.sourceIds) ? input.sourceIds : []);
  switch (op) {
    case "companies": return Array.isArray(v) && v.every(c => row(c) && text(c.ticker) &&
      text(c.name) && nullable(c.industry)) && unique(v.map(c => c.ticker));
    case "materials": return Array.isArray(v) && v.every(m => {
      if (!row(m) || !row(m.source) || !string(m.reason)) return false;
      const s = m.source;
      return s.ticker === input.ticker && kind(s.kind) && text(s.sourceId) && text(s.title) &&
        nullable(s.publisher) && (s.published === null || date(s.published)) &&
        nullable(s.url) && nullable(s.fileId) && text(s.retrievedAt);
    }) && unique(v.map(m => m.source.sourceId));
    case "integrate": return row(v) && list(v.facts, f => fact(f, ids)) && list(v.missing, text) &&
      list(v.conflicts, g => list(g, f => fact(f, ids)));
    case "draft": return sections(v, ids) && Array.isArray(v) && Array.isArray(input.chapters) &&
      v.length === input.chapters.length && input.chapters.every((c, i) => c.title === v[i].title);
    case "followup": return finding(v, ids);
  }
}
