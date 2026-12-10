"use client";
import { useCallback, useEffect, useRef, useState, Fragment } from "react";
import {
  motion,
  useMotionValue,
  useSpring,
  useTransform,
  type MotionValue,
} from "motion/react";
import { Check, Search, ArrowRight, ArrowLeft, FileText, Sheet, Download } from "lucide-react";
import { draftMarkdown, type ResearchDraft } from "@/lib/research-draft";
import type { ChapterChoice, CompanyHit, DraftSection, Fact, Finding, ResearchOperations, Source } from "@/lib/research-api";
import { ReportDateFilter } from "./report-date-filter";
import { StudioHeader } from "./studio-header";
import { chapters } from "@/lib/research-chapters";
import { requestResearch } from "@/lib/research-request";
import { useResearchQuery } from "./use-research-query";

const kindLabel = (source: Source) => source.kind === "financial-report" ? "财报" :
  source.kind === "research-report" ? "研报" : "补充";
function flattenSections(sections: DraftSection[], prefix = ""): { title: string; id: string; number: string; sub: number }[] {
  return sections.flatMap((s, i) => {
    const number = prefix + (i + 1);
    return [{ title: s.title, id: "outline-" + s.id, number, sub: prefix ? 1 : 0 },
      ...flattenSections(s.subsections ?? [], number + ".")];
  });
}
function SpecularButton({
  children,
  className = "",
  ...props
}: React.ComponentProps<"button">) {
  return (
    <button {...props} type="button" className={`specular-button ${className}`}>
      {children}
    </button>
  );
}
const steps = [
  "选产出物",
  "输入标的",
  "推荐研报和财报",
  "整合材料",
  "产出初稿",
];
function DockStep({
  index,
  current,
  allowed,
  mouse,
  onClick,
}: {
  index: number;
  current: number;
  allowed: boolean;
  mouse: MotionValue<number>;
  onClick: () => void;
}) {
  const ref = useRef<HTMLButtonElement>(null);
  const distance = useTransform(mouse, (x) => {
    const r = ref.current?.getBoundingClientRect();
    return r ? x - r.left - r.width / 2 : Infinity;
  });
  const scale = useSpring(
    useTransform(distance, [-110, 0, 110], [1, 1.16, 1]),
    { stiffness: 260, damping: 22 }
  );
  return (
    <button
      ref={ref}
      data-complete={index < current}
      disabled={!allowed}
      aria-current={current === index ? "step" : undefined}
      onClick={onClick}
    >
      <motion.span className="step-dot" style={{ scale }}>
        {index < current ? <Check size={16} /> : index + 1}
      </motion.span>
      <span>{steps[index]}</span>
    </button>
  );
}
export function ResearchStudio() {
  const [step, setStep] = useState(0),
    [selected, setSelected] = useState([0, 1, 2]),
    [brief, setBrief] = useState<number[]>([]);
  const [company, setCompany] = useState<CompanyHit | null>(null),
    [query, setQuery] = useState(""), [open, setOpen] = useState(false), [cursor, setCursor] = useState(-1);
  const [kindFilter, setKindFilter] = useState("全部");
  const [from, setFrom] = useState("");
  const [until, setUntil] = useState("");
  const [question, setQuestion] = useState("");
  const [answers, setAnswers] = useState<{ question: string; answer: Finding }[]>([]);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState("");
  const askController = useRef<AbortController | null>(null);
  useEffect(() => () => askController.current?.abort(), []);
  const [chosen, setChosen] = useState<Source[] | null>(null);
  const [extras, setExtras] = useState<{ fact: Fact; source: Source }[]>([]);
  const [field, setField] = useState(""), [value, setValue] = useState(""),
    [origin, setOrigin] = useState(""), [adding, setAdding] = useState(false);
  const [section, setSection] = useState("");
  const [hoverRow, setHoverRow] = useState<number | null>(null);
  const [focusRow, setFocusRow] = useState<number | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const draftRef = useRef<HTMLDivElement>(null);
  const mouse = useMotionValue(Infinity);
  const lookup = useResearchQuery("companies", step === 1 && (!company || open) ? { query: query.trim() } : null, 180);
  const matches = lookup.data ?? [];
  const rememberInitial = useCallback((items: ResearchOperations["materials"]["output"]) => {
    setChosen(previous => previous ?? items.map(m => m.source));
  }, []);
  const materials = useResearchQuery("materials", step === 2 && company ? {
    ticker: company.ticker, ...(from && { from }), ...(until && { until }),
    ...(kindFilter === "财报" && { kind: "financial-report" as const }),
    ...(kindFilter === "研报" && { kind: "research-report" as const }),
  } : null, 0, rememberInitial);
  const results = [...(materials.data ?? [])].sort((a,b) =>
    Number(b.source.kind === "financial-report") - Number(a.source.kind === "financial-report"));
  const evidence = [...(chosen ?? []), ...extras.map(item => item.source)];
  const sourceIds = evidence.map(source => source.sourceId);
  const choices: ChapterChoice[] = chapters.flatMap(([title], i) => selected.includes(i) && title
    ? [{ title, depth: brief.includes(i) ? "brief" : "deep" }] : []);
  const integration = useResearchQuery("integrate", company && step >= 3 ? {
    ticker: company.ticker, sourceIds, chapters: choices, supplementalFacts: extras.map(item => item.fact),
  } : null);
  const integrated = integration.data;
  const generation = useResearchQuery("draft", company && integrated && step === 4 ? {
    ticker: company.ticker, sourceIds, chapters: choices, ...integrated,
  } : null);
  const missing = integrated?.missing ?? [];
  const draftSections = generation.data;
  const notes = new Map<string, string[]>();
  const factKey = (f: Fact) => JSON.stringify([f.sourceId, f.field, f.value, f.period, f.basis, f.unit]);
  const describeFact = (f: Fact) => [String(f.value), f.unit, f.period, f.basis].filter(Boolean).join(" ");
  const conflictFacts = integrated?.conflicts.flat() ?? [];
  const conflictKeys = new Set(conflictFacts.map(factKey));
  for (const f of [...(integrated?.facts ?? []), ...conflictFacts]) {
    const note = f.field + "：" + describeFact(f) + " · " + f.locator +
      (conflictKeys.has(factKey(f)) ? "（冲突待核验）" : "");
    const existing = notes.get(f.sourceId) ?? [];
    if (!existing.includes(note)) notes.set(f.sourceId, [...existing, note]);
  }
  const draft: ResearchDraft | null = company && draftSections ? {
    title: company.name + "研究初稿", ticker: company.ticker, sources: evidence, notes, missing,
    chapters: draftSections.map((chapter,i) => ({ ...chapter, depth: choices[i]?.depth === "brief" ? "简洁" : "深度" })),
  } : null;
  const active = [null, lookup, materials, integration, generation][step];
  const available = (i: number) => i === 0 || (selected.length > 0 &&
    (i === 1 || (!!company && (i < 4 || (!!integrated && evidence.length > 0)))));
  function go(i: number) {
    if (!available(i) || i === step) return;
    askController.current?.abort();
    setAsking(false); setAskError(""); setQuestion(""); setAnswers([]);
    setStep(i); setSection(""); setHoverRow(null); setFocusRow(null);
    window.scrollTo(0, 0);
  }
  function pick(c: CompanyHit) {
    if (c.ticker !== company?.ticker) {
      setFrom(""); setUntil(""); setKindFilter("全部"); setChosen(null); setExtras([]);
      setAdding(false); setField(""); setValue(""); setOrigin("");
    }
    setCompany(c); setQuery(c.name); setOpen(false);
  }
  async function ask() {
    const q = question.trim();
    if (!q || !company || !draftSections || asking) return;
    const controller = new AbortController();
    askController.current = controller;
    setAsking(true); setAskError("");
    try {
      const answer = await requestResearch("followup", { ticker: company.ticker, sourceIds,
        sections: draftSections, question: q }, controller.signal);
      if (!controller.signal.aborted) {
        setAnswers(prev => [...prev, { question: q, answer }]); setQuestion("");
      }
    } catch (error) {
      if (!controller.signal.aborted) setAskError(error instanceof Error ? error.message : "追问失败。");
    } finally {
      if (!controller.signal.aborted) setAsking(false);
    }
  }
  useEffect(() => {
    if (step !== 4 || !draftRef.current) return;
    const article = draftRef.current.querySelector("article")!;
    const headings = Array.from(article.querySelectorAll<HTMLElement>("[data-outline]"));
    function track() {
      const top = article.getBoundingClientRect().top + 24;
      const current =
        headings.filter((h) => h.getBoundingClientRect().top <= top).pop() ??
        headings[0];
      if (current) setSection(current.id);
    }
    track();
    article.addEventListener("scroll", track, { passive: true });
    return () => article.removeEventListener("scroll", track);
  }, [step, draftSections]);
  const outline = flattenSections(draftSections ?? []);
  if (draft) outline.push({ title: "材料与核验", id: "draft-sources", number: "", sub: 0 });
  function exportDraft() {
    if (!draft) return;
    const link = document.createElement("a");
    const url = URL.createObjectURL(new Blob([draftMarkdown(draft)], { type: "text/markdown;charset=utf-8" }));
    link.href = url;
    link.download = draft.ticker + "-" + draft.title + ".md";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function paragraph(finding: Finding, index: number) {
    return <p key={index}>{finding.text}{finding.sourceIds.map(id => {
      const number = evidence.findIndex(m => m.sourceId === id) + 1;
      return <sup key={id}><a href={"#source-" + id} aria-label={"查看材料 " + number}>[{number}]</a></sup>;
    })}{finding.reviewReason && <small>（{finding.reviewReason}）</small>}</p>;
  }
  function renderSection(item: DraftSection, depth?: string): React.ReactNode {
    return <section id={"outline-" + item.id} key={item.id} data-outline className={depth ? undefined : "draft-subsection"}>
      {depth ? <><small>{depth}</small><h3>{item.title}</h3></> : <h4>{item.title}</h4>}
      {item.paragraphs.map(paragraph)}
      {item.subsections?.map(sub => renderSection(sub))}
    </section>;
  }
  const readingRow = outline.findIndex((item) => item.id === section);
  const center = hoverRow ?? focusRow ?? readingRow;
  const toggle = <T,>(list: T[], i: T) =>
    list.includes(i) ? list.filter((v) => v !== i) : [...list, i];
  function factRow(f: Fact, status: string) {
    return [f.field, describeFact(f), evidence.find(s => s.sourceId === f.sourceId)?.title ?? f.locator, status];
  }
  function table(title: string, rows: string[][]) {
    return (
      <section className="material-group">
        <h3>
          {title} <small>{rows.length}</small>
        </h3>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {["字段", "值", "来源", "状态"].map((s) => (
                  <th key={s}>{s}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i}>
                  {row.map((s, j) => (
                    <td key={j}>{s}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!rows.length && <p>暂无记录</p>}
      </section>
    );
  }
  return (
    <main id="main-content" className="desk">
      <StudioHeader />
      <div className="studio-inner">
        <nav
          className="step-nav"
          aria-label="研究流程"
          onPointerMove={(e) => mouse.set(e.clientX)}
          onPointerLeave={() => mouse.set(Infinity)}
        >
          {steps.map((s, i) => (
            <Fragment key={s}>
              {i > 0 && (
                <span className="connector">
                  <motion.i animate={{ scaleX: i <= step ? 1 : 0 }} />
                </span>
              )}
              <DockStep
                index={i}
                current={step}
                allowed={available(i)}
                mouse={mouse}
                onClick={() => go(i)}
              />
            </Fragment>
          ))}
        </nav>
        <motion.div
          key={step}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          className="step-body"
        >
          <div className="page-heading">
            <div>
              <small>个股研究工作台　/　0{step + 1}</small>
              <h1>{steps[step]}</h1>
            </div>
            <span>{company?.name ?? "研究工作台"}</span>
          </div>
          {active?.loading && <p role="status">正在{["", "查询公司", "获取材料", "归集材料", "生成初稿"][step]}…</p>}
          {active?.error && <p role="alert">{active.error} <SpecularButton onClick={active.retry}>重试</SpecularButton></p>}
          {step === 0 && (
            <>
              <p>选择要写入初稿的章节，并设置研究深度。</p>
              <SpecularButton
                className="select-all"
                onClick={() =>
                  setBrief((previous) =>
                    chapters
                      .map((_, i) => i)
                      .filter((i) => !previous.includes(i))
                  )
                }
              >
                反选全部
              </SpecularButton>
              <div className="chapter-list">
                {chapters.map(([name, ...subs], i) => (
                  <div className="chapter-row" key={name}>
                    <label>
                      <input
                        type="checkbox"
                        checked={selected.includes(i)}
                        onChange={() => setSelected(toggle(selected, i))}
                      />
                      <span>
                        <strong>{name}</strong>
                        <small>{subs.join("　·　")}</small>
                      </span>
                    </label>
                    <div className="segments">
                      {["深度", "简洁"].map((v, k) => (
                        <button
                          key={v}
                          aria-pressed={brief.includes(i) === !!k}
                          onClick={() =>
                            setBrief(
                              k
                                ? [...new Set([...brief, i])]
                                : brief.filter((x) => x !== i)
                            )
                          }
                        >
                          {v}
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
          {step === 1 && (
            <div className="search-area">
              <label htmlFor="company">公司名称或股票代码</label>
              <div className="search-box">
                <Search size={20} />
                <input
                  id="company"
                  role="combobox"
                  aria-expanded={open}
                  aria-controls="companies"
                  aria-activedescendant={
                    open && matches[cursor] ? "match-" + cursor : undefined
                  }
                  autoComplete="off"
                  placeholder="例如：宁德时代、600519"
                  value={query}
                  onFocus={() => { setCursor(-1); setOpen(true); }}
                  onBlur={() => setOpen(false)}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    setCompany(null);
                    setExtras([]);
                    setOpen(true);
                    setCursor(-1);
                  }}
                  onKeyDown={(e) => {
                    if (e.nativeEvent.isComposing) return;
                    if (e.key === "Escape") setOpen(false);
                    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                      e.preventDefault();
                      setOpen(true);
                      setCursor(
                        Math.max(
                          0,
                          Math.min(
                            matches.length - 1,
                            cursor + (e.key === "ArrowDown" ? 1 : -1)
                          )
                        )
                      );
                    }
                    if (e.key === "Enter" && open && matches[cursor])
                      pick(matches[cursor]);
                  }}
                />
              </div>
              {open && (
                <div className="suggest" role="listbox" id="companies" onPointerLeave={() => setCursor(-1)}>
                  {matches.map((c, i) => (
                    <button
                      key={c.ticker}
                      id={"match-" + i}
                      role="option"
                      aria-selected={i === cursor}
                      onPointerMove={() => setCursor(i)}
                      onPointerEnter={() => setCursor(i)}
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => pick(c)}
                    >
                      {c.name}
                      <small>{c.ticker}</small>
                    </button>
                  ))}
                  {lookup.data && !matches.length && <p>暂无匹配公司</p>}
                </div>
              )}
              {company && (
                <p>
                  已选标的　{company.name}　{company.ticker}　{company.industry}
                </p>
              )}
            </div>
          )}
          {step === 2 && (
            <>
              <p>勾选用于本次研究的材料。</p>
              <div className="material-types" role="group" aria-label="材料类型">
                {["全部", "财报", "研报"].map(kind => (
                  <button key={kind} aria-pressed={kindFilter === kind} onClick={() => setKindFilter(kind)}>{kind}</button>
                ))}
              </div>
              <ReportDateFilter
                from={from}
                until={until}
                latest={results.reduce((latest, { source: doc }) => (doc.published ?? "") > latest ? doc.published! : latest, "")}
                count={results.length}
                onChange={(start, end) => { setFrom(start); setUntil(end); }}
              />
              {materials.data && !results.length && (
                <p role="status">
                  {from && until && from > until
                    ? "结束日期须晚于或等于开始日期。"
                    : "当前筛选条件下暂无材料。"}
                </p>
              )}
              <div
                ref={listRef}
                className="animated-list"
                aria-label="推荐材料列表"
              >
                {results.map(({ source: m, reason }, i) => (
                  <motion.label
                    className="doc-row"
                    key={m.sourceId}
                    initial={{ opacity: 0, scale: 0.7 }}
                    whileInView={{ opacity: 1, scale: 1 }}
                    viewport={{ root: listRef, amount: 0.5 }}
                    transition={{
                      delay: Math.min(i, 3) * 0.06,
                      duration: 0.38,
                      ease: "easeOut",
                    }}
                  >
                    {m.kind === "financial-report" ? <Sheet aria-hidden="true" /> : <FileText aria-hidden="true" />}
                    <span>
                      <small>
                        {kindLabel(m)}　{m.published}
                      </small>
                      <strong>{m.title}</strong>
                      <small>{reason}</small>
                    </span>
                    <input
                      type="checkbox"
                      checked={sourceIds.includes(m.sourceId)}
                      onChange={() => setChosen(prev => (prev ?? []).some(s => s.sourceId === m.sourceId)
                        ? prev!.filter(s => s.sourceId !== m.sourceId) : [...(prev ?? []), m])}
                    />
                  </motion.label>
                ))}
              </div>
            </>
          )}
          {step === 3 && (
            <>
              <p>{evidence.length ? "按字段核对材料。不同来源给出的数值会并列保留。" : "尚未选用材料。可在下方补充一条有来源的记录，再生成初稿。"}</p>
              {table(
                "已归集",
                (integrated?.facts ?? []).filter(f => !conflictKeys.has(factKey(f))).map(f => factRow(f, "已归集"))
              )}
              {table(
                "缺口",
                missing.map((s) => [s, "—", "待补充", "缺少材料"])
              )}
              {table(
                "冲突",
                conflictFacts.map(f => factRow(f, "待核验"))
              )}
              <div className="tools">
                <SpecularButton onClick={() => setAdding(!adding)}>
                  补充材料
                </SpecularButton>
                <SpecularButton
                  onClick={integration.retry} disabled={integration.loading}
                >
                  重新归集
                </SpecularButton>
              </div>
              {adding && (
                <form
                  className="supplement"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!field.trim() || !value.trim() || !origin.trim())
                      return;
                    if (!company) return;
                    const sourceId = "manual-" + crypto.randomUUID();
                    setExtras([...extras, {
                      source: { sourceId, ticker: company.ticker, kind: "upload", title: origin.trim(),
                        publisher: null, published: null, url: null, fileId: null, retrievedAt: new Date().toISOString() },
                      fact: { sourceId, field: field.trim(), value: value.trim(), unit: null, period: null,
                        basis: null, locator: origin.trim(), excerpt: field.trim() + "：" + value.trim() },
                    }]);
                    setField("");
                    setValue("");
                    setOrigin("");
                    setAdding(false);

                  }}
                >
                  {[
                    [field, setField, "字段"],
                    [value, setValue, "值"],
                    [origin, setOrigin, "来源"],
                  ].map((entry, i) => (
                    <input
                      key={i}
                      required
                      aria-label={String(entry[2])}
                      placeholder={String(entry[2])}
                      value={String(entry[0])}
                      onChange={(e) =>
                        (entry[1] as (v: string) => void)(e.target.value)
                      }
                    />
                  ))}
                  <button>加入材料</button>
                </form>
              )}

            </>
          )}
          {draft && (
            <div className="draft-grid" ref={draftRef}>
              <nav
                aria-label="初稿目录"
                onPointerLeave={() => setHoverRow(null)}
                onBlur={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget))
                    setFocusRow(null);
                }}
              >
                <h3>目录</h3>
                {outline.map((item, row) => (
                  <a
                    key={item.id}
                    href={"#" + item.id}
                    data-distance={Math.min(
                      Math.abs(row - center),
                      Math.abs(row - readingRow)
                    )}
                    data-sub={item.sub > 0}
                    aria-current={section === item.id ? "location" : undefined}
                    onPointerEnter={() => setHoverRow(row)}
                    onFocus={() => setFocusRow(row)}
                    onClick={() => setSection(item.id)}
                  >
                    <span>{item.number}</span>
                    {item.title}
                  </a>
                ))}
              </nav>
              <article tabIndex={0} aria-label="初稿正文">
                <div className="draft-title">
                  <h2>{draft.title}</h2>
                  <SpecularButton onClick={exportDraft} title="下载 Markdown 初稿"><Download size={16} />导出初稿 (.md)</SpecularButton>
                </div>
                <p>{draft.ticker}　·　{draft.sources.length} 份材料</p>
                {draft.chapters.map(chapter => renderSection(chapter, chapter.depth))}
                <section id="draft-sources" data-outline>
                  <h3>材料与核验</h3>
                  {draft.sources.map((s, i) => <p id={"source-" + s.sourceId} key={s.sourceId}>
                    [{i + 1}] {s.title} · {kindLabel(s)}　{s.publisher}　{s.published}　{draft.notes.get(s.sourceId)?.join("；")}
                  </p>)}
                  {missing.length > 0 && <p>待补字段：{missing.join("、")}</p>}
                </section>
              </article>
            </div>
          )}
          <footer className="step-footer">
            {step > 0 && (
              <SpecularButton onClick={() => go(step - 1)}>
                <ArrowLeft size={15} />
                上一步
              </SpecularButton>
            )}
            {step < 4 && (
              <SpecularButton
                className="action"
                disabled={!available(step + 1)}
                onClick={() => go(step + 1)}
              >
                {step === 3 ? "生成初稿" : "下一步"}
                <ArrowRight size={16} />
              </SpecularButton>
            )}
          </footer>
        </motion.div>
      </div>
      {step === 4 && draft && (
        <aside className="followup">
          {answers.length > 0 && (
            <div className="answers" role="log" aria-label="追问记录">
              {answers.map((turn, i) => (
                <div key={i}>
                  <strong>{turn.question}</strong>
                  {paragraph(turn.answer, i)}
                </div>
              ))}
            </div>
          )}
          {askError && <p role="alert">{askError}</p>}
          <form onSubmit={e => { e.preventDefault(); void ask(); }}>
            <input
              aria-label="追问AI"
              placeholder="追问AI"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
            />
            <button disabled={asking || !question.trim()}>{asking ? "回答中…" : "发送"}</button>
          </form>
        </aside>
      )}
    </main>
  );
}
