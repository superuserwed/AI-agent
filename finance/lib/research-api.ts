/** JSON contracts for the reserved /api/research endpoints. */
export type CompanyHit = { ticker: string; name: string; industry: string | null };
export type ReportKind = "financial-report" | "research-report";
export type Source = {
  sourceId: string;
  ticker: string;
  kind: ReportKind | "market-data" | "filing" | "upload" | "estimate";
  title: string;
  publisher: string | null;
  published: string | null;
  url: string | null;
  fileId: string | null;
  retrievedAt: string;
  summary?: string;
  dataAsOf?: string;
  linkStatus?: "accessible" | "expired" | "unchecked";
};
export type Fact = {
  field: string;
  value: number | string;
  unit: string | null;
  period: string | null;
  basis: string | null;
  sourceId: string;
  locator: string;
  excerpt: string;
};
export type Finding = {
  paragraphId?: string;
  text: string;
  sourceIds: string[];
  evidenceRefs?: { sourceId: string; locator: string }[];
  status: "verified" | "needs-review";
  reviewReason?: string;
};
export type DraftSection = {
  id: string;
  title: string;
  paragraphs: Finding[];
  subsections?: DraftSection[];
};
export type IntegrationResult = { facts: Fact[]; missing: string[]; conflicts: Fact[][] };
export type ChapterChoice = { title: string; depth: "deep" | "brief" };
type Scope = { ticker: string; sourceIds: string[] };
export type ResearchOperations = {
  companies: { input: { query: string }; output: CompanyHit[] };
  materials: { input: { ticker: string; from?: string; until?: string; kind?: ReportKind }; output: { source: Source; reason: string }[] };
  integrate: { input: Scope & { chapters?: ChapterChoice[]; supplementalFacts: Fact[] }; output: IntegrationResult };
  draft: { input: Scope & { chapters: ChapterChoice[]; facts: Fact[]; missing?: string[]; conflicts?: Fact[][] }; output: DraftSection[] };
  followup: { input: Scope & { sections: DraftSection[]; question: string }; output: Finding };
};
export type ResearchError = { error: { code: string; message: string } };
