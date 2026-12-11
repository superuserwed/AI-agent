"use client";
import { useState } from "react";

const chapters = [
  { id: "company", title: "公司质地与竞争格局", desc: "公司做什么、如何赚钱、竞争力来自哪里。" },
  { id: "thesis", title: "投资逻辑、增长驱动与预期差", desc: "增长驱动、关键变量与市场预期。" },
  { id: "financials", title: "财务验证与估值定位", desc: "财务表现与估值框架。" },
  { id: "risks", title: "风险因素", desc: "可能影响研究判断的短期与中期风险。" },
  { id: "conclusion", title: "核心结论", desc: "核心观点与需要持续跟踪的问题。" },
];
const steps = ["选产出物", "输入标的", "推荐研报", "整合材料", "产出初稿"];
type Source = { sourceId: string; title: string; kind?: string; publisher: string | null; published: string | null; url: string | null };
type SearchResult = { status: string; message: string; results: { title: string; url: string; snippet: string }[] };
type Result = { skill_version?: "1.0" | "2.0"; ticker: string; company_name: string; as_of: string; status: string; buffer?: { financial_statements?: { statements?: Record<string, { status: string; records: Record<string, unknown>[] }> }; web_search?: { status: string; message?: string; domestic?: SearchResult; international?: SearchResult } }; data_quality?: { status: string; missing_statements: string[]; warnings: string[]; note: string }; source_diagnostics?: { source: string; status: string; count: number; latest?: string | null; message: string }[]; supervisor_events?: { stage: string; action: string; reason: string; decision_by: string }[]; material_buffer: { source: Source; reason: string }[]; evidence?: { sourceId: string; page: number; text: string }[]; document_errors?: { sourceId: string; reason: string }[]; chapter_drafts: { id: string; title: string; text: string; invalid_references: string[] }[] };

function DraftText({ text, result }: { text: string; result: Result }) {
  const [selectedRef, setSelectedRef] = useState<{ id: string; page: number } | null>(null);
  const sources = result.material_buffer.map(item => item.source);
  const cleanText = text.replace(/^\s{0,3}#{1,6}\s*/gm, "").replace(/\*\*/g, "");
  const parts = cleanText.split(/(\[(?:akshare|sec)-[a-zA-Z0-9]+:p\d+\])/gi);
  const selectedSource = sources.find(source => source.sourceId === selectedRef?.id);
  const selectedPage = result.evidence?.find(item => item.sourceId === selectedRef?.id && item.page === selectedRef?.page);
  return <>
    <article className="mvp-draft">{parts.map((part, index) => {
      const ref = /^\[((?:akshare|sec)-[a-zA-Z0-9]+):p(\d+)\]$/i.exec(part);
      if (!ref) return part;
      const sourceIndex = sources.findIndex(source => source.sourceId === ref[1]);
      const page = Number(ref[2]);
      if (sourceIndex < 0) return <span key={index} className="mvp-cite-invalid" title="引用来源无法识别">〔来源待核验〕</span>;
      return <button key={index} type="button" className="mvp-cite" aria-label={`查看来源 ${sourceIndex + 1}，第 ${page} 页`} onClick={() => setSelectedRef({ id: ref[1]!, page })}>〔{sourceIndex + 1}〕</button>;
    })}</article>
    {selectedRef && <div className="mvp-cite-detail" role="region" aria-label="引用来源详情">
      <div><strong>引用来源</strong><button type="button" onClick={() => setSelectedRef(null)} aria-label="关闭来源详情">×</button></div>
      <p>{selectedSource?.title ?? "来源未知"}</p><small>{selectedSource?.publisher ?? "机构未知"} · {selectedSource?.published ?? "日期未知"} · {selectedRef.id.startsWith("sec-") ? `文本片段 ${selectedRef.page}` : `第 ${selectedRef.page} 页`}</small>
      {selectedPage ? <p className="mvp-cite-excerpt">{selectedPage.text.slice(0, 600)}{selectedPage.text.length > 600 ? "…" : ""}</p> : <p>该页未在本次读取的材料中，需核验。</p>}
      {selectedSource?.url && <a href={selectedRef.id.startsWith("sec-") ? selectedSource.url : `${selectedSource.url.split("#")[0]}#page=${selectedRef.page}`} target="_blank" rel="noreferrer">{selectedRef.id.startsWith("sec-") ? "打开原文 ↗" : `打开原文第 ${selectedRef.page} 页 ↗`}</a>}
    </div>}
  </>;
}

export function ResearchMvp() {
  const [step, setStep] = useState(0), [selected, setSelected] = useState<string[]>(["company", "thesis", "financials"]), [depth, setDepth] = useState("brief"), [ticker, setTicker] = useState("");
  const [skillVersion, setSkillVersion] = useState<"1.0" | "2.0">("1.0");
  const [result, setResult] = useState<Result | null>(null), [loading, setLoading] = useState(false), [error, setError] = useState(""), [activeChapter, setActiveChapter] = useState("");
  const toggle = (id: string) => setSelected(s => s.includes(id) ? s.filter(x => x !== id) : [...s, id]);
  async function run(generate: boolean) {
    if (!/^(?:\d{6}|[A-Za-z]{1,5}(?:[.-][A-Za-z])?)$/.test(ticker.trim())) { setError("请输入六位 A 股代码或美股代码。"); setStep(1); return; }
    if (generate && selected.length === 0) { setError("请至少选择一个章节。"); setStep(0); return; }
    setLoading(true); setError(""); if (generate) setStep(3);
    try {
      const response = await fetch("/api/research-run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ticker, depth, skill_version: skillVersion, generate_draft: generate, chapters: chapters.filter(c => selected.includes(c.id)).map(c => c.id) }) });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.error === "string" ? data.error : "请求失败，请重试。");
      setResult(data); setActiveChapter(data.chapter_drafts?.[0]?.id ?? ""); setStep(generate ? 3 : 2);
    } catch (e) { setError(e instanceof Error ? e.message : "请求失败，请重试。"); }
    finally { setLoading(false); }
  }
  async function downloadWord() {
    if (!result?.chapter_drafts?.length) return;
    setError("");
    try {
      const response = await fetch("/api/research-export", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(result) });
      if (!response.ok) throw new Error("Word 导出失败，请稍后重试。");
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a"); link.href = url; link.download = `research-${result.ticker}.docx`; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError(e instanceof Error ? e.message : "Word 导出失败。"); }
  }
  const draft = result?.chapter_drafts?.find(d => d.id === activeChapter);
  return <main className="mvp"><header className="mvp-header"><div className="mvp-brand"><span>研</span><div><strong>AI 投研工作台</strong><small>DEEP STOCK RESEARCH · MVP</small></div></div><div className="mvp-badges"><span>● 研究工作台</span><span>初稿需人工复核</span></div></header>
    <div className="mvp-shell"><nav className="mvp-steps" aria-label="研究步骤">{steps.map((name, i) => <button key={name} type="button" className={i === step ? "current" : i < step ? "done" : ""} onClick={() => { if (!loading && (i <= 1 || result)) setStep(i); }}><i>{i < step ? "✓" : i + 1}</i><span><b>{name}</b><small>{["章节 + 档位", "公司代码", "查询资料", "正文与来源", "带溯源初稿"][i]}</small></span></button>)}</nav>
      <div className="mvp-grid"><aside className="mvp-aside"><div className="mvp-aside-head">大章节 <button type="button" onClick={() => setSelected(selected.length === chapters.length ? [] : chapters.map(c => c.id))}>{selected.length === chapters.length ? "清空" : "全选"}</button></div><div className="mvp-side-chapters">{chapters.map((c, i) => <label key={c.id}><input type="checkbox" checked={selected.includes(c.id)} onChange={() => toggle(c.id)} /><span>{["一", "二", "三", "四", "五"][i]}、{c.title}</span></label>)}</div><div className="mvp-aside-section"><span>详略档位</span><div className="mvp-depth">{([["deep", "深度"], ["brief", "简约"]] as const).map(([v, name]) => <button type="button" key={v} className={depth === v ? "active" : ""} onClick={() => setDepth(v)}>{name}<small>{v === "deep" ? "更多背景与分析" : "突出研究要点"}</small></button>)}</div></div><div className="mvp-aside-section"><span>写作 Skill</span><div className="mvp-depth">{(["1.0", "2.0"] as const).map(version => <button type="button" key={version} disabled={loading} className={skillVersion === version ? "active" : ""} onClick={() => { setSkillVersion(version); setResult(null); if (step > 1) setStep(1); }}>Skill {version}<small>{version === "1.0" ? "原版写作指南" : "新版写作指南"}</small></button>)}</div>{skillVersion === "2.0" && <p>生成时使用 2.0 写作规则；来源台账和完整校验尚未接入，结果仅供人工复核。</p>}</div><div className="mvp-aside-section"><span>研究标的</span><input aria-label="证券代码" placeholder="A 股代码或 AAPL" value={ticker} onChange={e => {setTicker(e.target.value); setResult(null);}} /><button type="button" className="mvp-primary wide" disabled={loading} onClick={() => run(false)}>{loading ? "正在查询…" : "查询研报"}</button><p>支持 A 股研报与美股 SEC 披露文件检索。</p></div></aside>
      <section className="mvp-panel">{result?.supervisor_events?.length ? <details className="mvp-supervisor"><summary>查看总控运行记录（{result.supervisor_events.length} 步）</summary>{result.supervisor_events.map((event, index) => <p key={index}>{event.stage} → {event.action}：{event.reason}（{event.decision_by === "model" ? "模型" : "规则"}）</p>)}</details> : null}{error && <div className="mvp-error" role="alert">{error}</div>}
        {step === 0 && <><div className="mvp-title"><div><h1>选产出物</h1><p>选择需要研究的章节和详略档位。</p></div><span>已选 {selected.length} / 5 章</span></div><div className="mvp-cards">{chapters.map((c, i) => <label key={c.id} className={selected.includes(c.id) ? "mvp-card selected" : "mvp-card"}><input type="checkbox" checked={selected.includes(c.id)} onChange={() => toggle(c.id)} /><div><h2><em>{["一", "二", "三", "四", "五"][i]}、</em>{c.title}</h2><p>{c.desc}</p></div></label>)}</div><div className="mvp-footer"><span>章节选择可随时调整</span><button type="button" className="mvp-primary" onClick={() => setStep(1)}>下一步：输入标的 →</button></div></>}
        {step === 1 && <><div className="mvp-title"><div><h1>输入标的</h1><p>输入 A 股或美股代码，查询该公司的研究资料。</p></div></div><div className="mvp-search"><input placeholder="例如：600519 或 AAPL" value={ticker} onChange={e => {setTicker(e.target.value); setResult(null);}} onKeyDown={e => {if (e.key === "Enter" && !loading) run(false);}} /><button type="button" className="mvp-primary" disabled={loading} onClick={() => run(false)}>{loading ? "正在检索…" : "确认并检索"}</button></div><p className="mvp-note">支持六位 A 股代码和美股代码，截止日期自动使用当天。</p><div className="mvp-footer"><button type="button" onClick={() => setStep(0)}>← 返回选章节</button></div></>}
        {step === 2 && <><div className="mvp-title"><div><h1>推荐研报</h1><p>{result ? `${result.company_name} · ${result.ticker} · 截至 ${result.as_of}` : "请先查询标的"}</p></div><span>{result?.material_buffer.length ?? 0} 篇资料</span></div>{result?.buffer?.financial_statements?.statements && <div className="mvp-source-status"><strong>财务三表与数据检查</strong>{Object.entries(result.buffer.financial_statements.statements).map(([name, item]) => <p key={name}>{({balance_sheet:"资产负债表",income_statement:"利润表",cash_flow:"现金流量表"} as Record<string,string>)[name] ?? name}：{item.status === "ok" ? `已获取 ${item.records.length} 条原始数据` : "暂未获取"}</p>)}<p>{result.data_quality?.note}</p>{result.data_quality?.warnings?.map(w => <p key={w}>{w}</p>)}<p>公开网页搜索：{result.buffer.web_search?.message ?? result.buffer.web_search?.status}</p>{([result.buffer.web_search?.domestic, result.buffer.web_search?.international] as (SearchResult | undefined)[]).map((group, index) => group && <div key={index}><p>{index === 0 ? "中文检索" : "英文检索"}：{group.message}</p>{group.results.map(item => <p key={item.url}><a href={item.url} target="_blank" rel="noreferrer">{item.title || item.url} ↗</a></p>)}</div>)}</div>}{result?.source_diagnostics && <div className="mvp-source-status"><strong>数据来源状态</strong>{result.source_diagnostics.map(item => <p key={item.source}>{item.source}：{item.message}{item.latest ? `（该来源最新记录：${item.latest}）` : ""}</p>)}</div>}{!result?.material_buffer.length ? <p className="mvp-empty">已接入的数据源在近一年内没有返回研报。可查看下方各来源检索状态。</p> : <div className="mvp-reports">{result.material_buffer.map(({source, reason}) => <article key={source.sourceId}><div className="mvp-tags"><span>{source.kind === "financial-report" ? "法定披露" : "研报"}</span><span>来源待核验</span></div><h2>{source.title}</h2><p>{source.publisher || "机构未知"}　{source.published || "日期未知"}</p><div className="mvp-reason"><b>为什么相关</b><p>{reason}</p></div>{source.url && <a href={source.url} target="_blank" rel="noreferrer">打开原文 ↗</a>}</article>)}</div>}<div className="mvp-footer"><button type="button" onClick={() => setStep(1)}>← 返回标的</button><button type="button" className="mvp-primary" disabled={loading || !result?.material_buffer.length} onClick={() => run(true)}>{loading ? "正在读取资料并生成…" : "读取资料并生成初稿 →"}</button></div></>}
        {step === 3 && <><div className="mvp-title"><div><h1>整合材料</h1><p>当前任务中已读取的正文及失败情况。</p></div><span>{result?.evidence?.length ?? 0} 页已读取</span></div>{loading && <div className="mvp-progress" role="status" aria-live="polite"><span className="mvp-spinner"/><div><strong>正在整合材料并撰写初稿</strong><p>正在读取研报正文、整理来源，并按章节生成内容，请稍候。</p></div></div>}{!loading && result?.document_errors?.map(x => <div className="mvp-error" key={x.sourceId}>{x.sourceId}：{x.reason}</div>)}{!loading && !result?.evidence?.length && <p className="mvp-empty">没有可读取的正文，暂时无法生成初稿。</p>}{!loading && !!result?.evidence?.length && <p className="mvp-note">已读取 {result.evidence.length} 页正文，可继续查看初稿。</p>}<div className="mvp-footer"><button type="button" disabled={loading} onClick={() => setStep(2)}>← 返回研报</button>{!loading && !!result?.chapter_drafts?.length && <button type="button" className="mvp-primary" onClick={() => setStep(4)}>查看初稿 →</button>}</div></>}
        {step === 4 && <><div className="mvp-title"><div><h1>{result?.company_name || "个股研究"} · 个股研究初稿</h1><p>{result?.ticker}　·　{result?.as_of}　·　Skill {result?.skill_version ?? "1.0"}　·　初稿需人工复核</p></div></div>{result?.chapter_drafts?.length ? <><div className="mvp-tabs">{result.chapter_drafts.map(d => <button type="button" key={d.id} className={d.id === activeChapter ? "active" : ""} onClick={() => setActiveChapter(d.id)}>{d.title}</button>)}</div>{draft && <><div className="mvp-note">点击角标查看研报和页码，请对照原文复核。{draft.invalid_references.length > 0 && " 本章存在未识别引用。"}</div><DraftText key={draft.id} text={draft.text} result={result!} /></>}</> : <p className="mvp-empty">还没有初稿，请先检索研报并生成。</p>}<div className="mvp-footer"><button type="button" onClick={() => setStep(2)}>← 返回研报</button><div className="mvp-actions"><button type="button" onClick={() => setStep(3)}>查看材料</button><button type="button" className="mvp-primary" onClick={downloadWord}>下载 Word</button></div></div></>}
      </section></div></div></main>;
}
