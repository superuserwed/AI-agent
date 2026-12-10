"use client";

import {
  ArrowDownRight,
  ArrowRight,
  BarChart3,
  Bell,
  BookOpen,
  ChevronDown,
  CircleHelp,
  FileText,
  Layers2,
  Plus,
  Search,
  Sparkles,
  Upload,
} from "lucide-react";
import { useState } from "react";

const companies = [
  { name: "宁德时代", ticker: "300750.SZ", price: "¥ 187.42", change: "+1.83%", sector: "电池制造" },
  { name: "贵州茅台", ticker: "600519.SH", price: "¥ 1,486.00", change: "−0.62%", sector: "白酒" },
  { name: "腾讯控股", ticker: "0700.HK", price: "HK$ 512.00", change: "+0.94%", sector: "互联网" },
];

const documents = [
  { type: "年报", title: "2024 年年度报告", detail: "公司披露 · 2025.03.15", status: "已解析" },
  { type: "季报", title: "2025 年第三季度报告", detail: "公司披露 · 2025.10.28", status: "已解析" },
  { type: "研报", title: "动力电池行业深度：格局与盈利修复", detail: "演示资料 · 2025.11.06", status: "待核验" },
];

const chapters = ["公司质地与竞争格局", "投资逻辑与增长驱动", "财务表现与估值", "风险因素"];

export function ResearchWorkbench() {
  const [companyIndex, setCompanyIndex] = useState(0);
  const [activeTab, setActiveTab] = useState("研究概览");
  const [selectedDocs, setSelectedDocs] = useState([true, true, true]);
  const [generated, setGenerated] = useState(false);
  const [citationOpen, setCitationOpen] = useState(false);
  const company = companies[companyIndex] ?? companies[0]!;

  function toggleDoc(index: number) {
    setSelectedDocs((current) => current.map((value, i) => i === index ? !value : value));
  }

  return (
    <main id="main-content" className="research-app">
      <aside className="research-rail" aria-label="主导航">
        <a className="brand-mark" href="#top" aria-label="研序首页"><span>研</span></a>
        <nav className="rail-links">
          <a className="rail-link rail-link-active" href="#overview" aria-label="研究工作台" title="研究工作台"><Layers2 size={19} /></a>
          <a className="rail-link" href="#documents" aria-label="资料库" title="资料库"><BookOpen size={19} /></a>
          <a className="rail-link" href="#market" aria-label="市场观察" title="市场观察"><BarChart3 size={19} /></a>
        </nav>
        <div className="rail-bottom"><button className="rail-link" aria-label="帮助" title="帮助"><CircleHelp size={19} /></button></div>
      </aside>

      <div className="research-main" id="top">
        <header className="workbench-header">
          <div className="wordmark"><span className="wordmark-symbol">研</span><span>研序</span><span className="wordmark-divider">/</span><span className="wordmark-subtitle">个股研究</span></div>
          <div className="header-actions"><span className="demo-label"><i />演示工作区</span><button className="icon-button" aria-label="通知"><Bell size={17} /></button><button className="avatar-button" aria-label="账户">W</button></div>
        </header>

        <div className="workspace-content" id="overview">
          <div className="page-heading"><div><div className="eyebrow">RESEARCH DESK <span>·</span> 研究工作台</div><h1>把材料，变成判断。</h1><p>从公司披露到研究结论，每一步都有据可查。</p></div><button className="secondary-button"><Upload size={15} /> 导入资料</button></div>

          <section className="company-strip" id="market" aria-label="当前研究标的">
            <div className="company-identity"><div className="company-monogram">{company.name[0]}</div><div><div className="company-name-row"><h2>{company.name}</h2><button className="ticker-select" onClick={() => setCompanyIndex((companyIndex + 1) % companies.length)} aria-label="切换研究标的">{company.ticker}<ChevronDown size={13} /></button></div><span className="company-sector">{company.sector} <span>·</span> A 股</span></div></div>
            <div className="quote-block"><div className="quote-price">{company.price}</div><div className="quote-change"><ArrowDownRight size={13} /> {company.change} <span>演示行情</span></div></div>
            <div className="company-meta"><span>研究状态</span><strong><i /> 资料已就绪</strong></div>
            <button className="icon-button company-search" aria-label="搜索公司"><Search size={17} /></button>
          </section>

          <div className="content-grid">
            <section className="research-column">
              <div className="section-tabs" role="tablist" aria-label="研究内容">
                {["研究概览", "研究初稿", "资料来源"].map((tab) => <button key={tab} role="tab" aria-selected={activeTab === tab} className={activeTab === tab ? "section-tab active" : "section-tab"} onClick={() => setActiveTab(tab)}>{tab}{tab === "资料来源" && <span className="tab-count">03</span>}</button>)}
                <span className="updated-at">更新于 10:42</span>
              </div>

              {activeTab === "研究概览" && <div className="overview-panel">
                <div className="thesis-block"><div className="thesis-top"><span className="eyebrow">研究摘要 <span>·</span> 初步观察</span><span className="draft-status"><i />待核验</span></div><p>全球动力电池需求保持增长，宁德时代的规模优势与产品迭代能力仍是核心竞争力。盈利弹性取决于高端产品占比提升与原材料成本变化。</p><button className="citation-link" onClick={() => setCitationOpen(true)}><FileText size={14} /> 查看依据 <span>[1]</span><ArrowRight size={13} /></button></div>
                <div className="metric-row"><div className="metric"><span>资料覆盖</span><strong>3 <small>/ 4 章节</small></strong><div className="metric-bar"><i style={{ width: "74%" }} /></div></div><div className="metric"><span>来源可信度</span><strong>待核验 <small>研报引用 1 处</small></strong><div className="trust-line"><i /><i /><i /></div></div><div className="metric"><span>研究范围</span><strong>深度研究 <small>4 个章节</small></strong><div className="scope-caption">财务 · 竞争 · 估值 · 风险</div></div></div>
                <div className="chapters-heading"><div><h3>研究结构</h3><span>基于现有材料生成的章节提纲</span></div><button className="text-button">编辑范围 <ArrowRight size={14} /></button></div>
                <div className="chapter-list">{chapters.map((chapter, index) => <button className="chapter-row" key={chapter} onClick={() => setActiveTab("研究初稿")}><span className="chapter-number">0{index + 1}</span><span className="chapter-title">{chapter}</span><span className={index === 2 ? "chapter-state state-gap" : "chapter-state"}>{index === 2 ? "需补充资料" : index === 3 ? "待生成" : "可生成"}</span><ArrowRight size={15} className="chapter-arrow" /></button>)}</div>
                <div className="generate-row"><div><Sparkles size={16} /><span>依据所选材料生成带来源的研究初稿</span></div><button className="primary-button" onClick={() => { setGenerated(true); setActiveTab("研究初稿"); }}>{generated ? "重新生成" : "生成研究初稿"}<ArrowRight size={15} /></button></div>
              </div>}

              {activeTab === "研究初稿" && <div className="draft-panel"><div className="draft-heading"><div><span className="eyebrow">RESEARCH NOTE <span>·</span> 演示内容</span><h2>宁德时代：规模优势与盈利修复</h2></div><button className="secondary-button" onClick={() => setCitationOpen(true)}><FileText size={15} /> 引用来源</button></div><div className="draft-copy"><h3>一、公司质地与竞争格局</h3><p>公司在动力电池领域具备显著的规模化制造基础，持续的研发投入支持产品性能迭代。随着行业竞争从产能扩张转向成本控制与技术路线优化，产品结构和客户组合将影响盈利质量。</p><p className="inline-citation">上述判断参考公司年度报告披露的业务构成与研发投入，以及行业研究资料对竞争格局的描述。<button onClick={() => setCitationOpen(true)}>[1]</button></p><h3>二、投资逻辑与增长驱动</h3><p>后续可重点跟踪储能业务增速、海外产能进展，以及高能量密度产品的客户验证情况。当前材料尚不足以支持对分部盈利与市场份额作出定量判断。</p><div className="draft-notice"><CircleHelp size={16} /><span>演示草稿仅展示交互流程，内容为示例文本，需结合原始披露逐项核验。</span></div></div></div>}

              {activeTab === "资料来源" && <div className="sources-panel"><div className="sources-heading"><div><h3>研究资料</h3><span>已纳入本次研究的来源</span></div><button className="text-button"><Plus size={14} /> 添加资料</button></div>{documents.map((doc) => <div className="source-row" key={doc.title}><div className="source-type">{doc.type}</div><div className="source-copy"><strong>{doc.title}</strong><span>{doc.detail}</span></div><span className={doc.status === "已解析" ? "source-status" : "source-status pending"}>{doc.status}</span><button className="icon-button source-menu" aria-label={`查看${doc.title}`} onClick={() => setCitationOpen(true)}><ArrowRight size={15} /></button></div>)}</div>}
            </section>

            <aside className="materials-panel" id="documents"><div className="materials-heading"><div><h3>研究资料</h3><span>选择本次研究使用的材料</span></div><button className="icon-button" aria-label="搜索资料"><Search size={16} /></button></div><div className="materials-summary"><span>可用资料</span><strong>{documents.length} 份</strong></div><div className="document-list">{documents.map((doc, index) => <label className="document-item" key={doc.title}><input type="checkbox" checked={selectedDocs[index]} onChange={() => toggleDoc(index)} /><span className="file-icon"><FileText size={17} /></span><span className="document-copy"><strong>{doc.title}</strong><small>{doc.type} <i />{doc.detail.split("·")[1]?.trim()}</small></span><span className={doc.status === "已解析" ? "doc-dot" : "doc-dot dot-pending"} title={doc.status} /></label>)}</div><button className="add-material"><Plus size={15} /> 添加研究资料</button><div className="source-note"><span className="note-rule" /><div><strong>溯源就绪</strong><p>生成内容将标注引用位置与原始资料，便于逐条核验。</p></div></div></aside>
          </div>
          <footer className="workbench-footer"><span>研序 <i>·</i> 个股研究工作台</span><span>演示数据 <i>·</i> 非投资建议</span></footer>
        </div>
      </div>

      {citationOpen && <div className="drawer-backdrop" role="presentation" onClick={() => setCitationOpen(false)}><aside className="citation-drawer" role="dialog" aria-modal="true" aria-labelledby="citation-title" onClick={(event) => event.stopPropagation()}><div className="drawer-header"><div><span className="eyebrow">SOURCE <span>·</span> 引用详情</span><h2 id="citation-title">研究依据</h2></div><button className="icon-button close-button" onClick={() => setCitationOpen(false)} aria-label="关闭">×</button></div><div className="citation-card"><div className="citation-card-top"><span className="source-type">年报</span><span className="verification-label"><i />可核验</span></div><h3>2024 年年度报告</h3><p>公司披露 · 2025 年 3 月 15 日</p><div className="citation-excerpt">“公司持续围绕材料体系、结构创新和制造工艺开展研发，推动产品性能与制造效率提升。”</div><div className="citation-location"><FileText size={14} /> 管理层讨论与分析 <span>·</span> 第 28 页</div></div><div className="drawer-bottom"><span>引用位置 [1]</span><button className="secondary-button" onClick={() => setCitationOpen(false)}>返回研究稿 <ArrowRight size={14} /></button></div></aside></div>}
    </main>
  );
}
