# 研序 · AI 投研工作台

Aim：给研究员一份能回到原文核查的个股研究初稿。输入证券代码、研究深度、章节和 Skill 版本，系统收集研报和公司披露，记录材料缺口，按章研究，并提供 Word 工作底稿及检查结果。

**第一次接手**　按 [本地启动](#本地启动) 打开工作台。

## 为什么做这个系统

同一家公司，公司年报描述过去一个会计年度的经营表现，公司季报披露新的经营变化，券商点评又会引入公司的未来盈利预测。研究员如果要完成一篇研报，通常要在几个网站和几十份 PDF 之间切换，手工对齐研报日期、检查数值与信源，再把结论、图表和引用搬进 Word。交接给下一位研究员时，最容易丢失的是一个判断的依据、当时能看到的资料，以及还有哪些问题没查清。

| 传统流程中的问题 | 系统已经做的事 | 研究员仍要判断的事 |
|---|---|---|
| 找到的链接很多，能读的原文很少 | 分开记录目录、正文位置和解析失败，按条件补搜 | 资料是否独立、是否覆盖核心问题 |
| 老财报和新预测混在一起 | 固定截止日 T0，记录披露日、期间和时间类别，筛选未来披露 | 混合段落中每个数字的口径、修订和实际生效时间 |
| 不同章节重复下载和摘录 | 共享材料池，章节按任务检索，投资逻辑与财务并行 | 关键假设是否合理、能否跨章复用 |
| 成稿后复核繁琐 | 引用关联来源 ID 和页码，导出时运行 Skill 2.4 校验器 | 核对原文、模型与最终结论，处理未通过的检查 |

当前以 A 股个股研究为主。美股有 SEC 数据入口，但法定披露与券商研报的数量门槛不同，美股全流程仍可能停在材料检查。系统交付物是待复核初稿。

## 模块图

```mermaid
flowchart LR
    U[研究员] --> UI[Next.js 工作台]
    UI --> API[Next.js 同源 API]
    API --> F[FastAPI]
    F --> G[LangGraph 主图]
    G --> P[数据源与正文解析]
    P --> B[(材料池与证据)]
    B --> R[时间筛选与语义检索]
    R --> A[章节研究]
    B --> A
    G --> A
    S[Skill 指引] --> A
    M[DeepSeek] --> A
    Q[百炼向量服务] --> R
    A --> T[时间验收]
    T --> UI
    F --> W[Word 与图表工具]
    W --> V[2.4 交付检查]
    V --> UI
```

主流程使用 [FastAPI 入口](langgraph-backend/app.py) 的研究接口。
程序中有一个总控 agent 实时监控着程序的运行，一旦程序运行出现 bug，它会调用工具想办法进行解决。程序的链路是：发起请求以后，搜索引擎、程序会分别进行搜索相关公司的研报、财报、新闻等数据，将数据集中在buffer中；然后使用RAG进行向量化存储，并且使用算法 RAPTOR 对文本进行分类处理，以减少大模型的幻觉的产生；接下来开始章节写作，首先载入 skill，并且检查数据数量、质量是否符合最低写作标准，不够的话再去查再获取；在写作期间，autonomous agent 会将每一个章节的 skill 都会被拆分成不同的独立subtask，并且以完成所有 subtask 为目标，若无法完成则会标记；最后进行全文校验（28道工序），若不能完成校验，程序会标记还有什么要求是无法完成的。

## 为什么使用 LangGraph

研究任务有三个特殊要求。数据源可能失败，需要根据已尝试过的动作决定是否重试。两个章节可以同时研究，但风险章要等它们交接。部分任务即使拿不到证据也必须留下缺口。这些约束集中在 [主图](langgraph-backend/research_graph.py) 和 [总控规则](langgraph-backend/supervisor.py)，便于单独测试路由、分支汇合和异常退出。

当前主图注册七个节点。Part 0–5 是业务阶段，部分阶段复用同一个 execute 节点。

```mermaid
flowchart TD
    START --> supervisor
    supervisor -->|首次查询目录前| prepare_time
    prepare_time --> execute
    supervisor -->|准备材料或写第 1、4、5 章| execute
    execute --> supervisor
    supervisor -->|进入并行阶段| part2
    supervisor -->|进入并行阶段| part3
    part2 --> join_parts
    part3 --> join_parts
    join_parts --> supervisor
    supervisor -->|已有初稿且正常结束| temporal_validation
    temporal_validation --> END
    supervisor -->|仅查询或触发停止条件| END
```

总控先由程序计算允许的动作，也就是说 graph 其实是一个自动的workflow，总控是不会随意干涉 workflow 的自主执行的。当存在多个选择时，模型可以建议下一步，返回无效动作或服务失败时使用程序的硬规则回退。总控记录决策来源、理由、已读数量和错误，沿用 20 次决策预算（while i < 20:）。它不会审批章节中的每一次检索。

## Autonomous Agent 如何研究

[章节执行器](langgraph-backend/company_agent.py) 把对应章节的研究指引、引用规则、时间基准和授权工具交给模型。模型决定先查什么、是否换词、何时提出结论，程序校验参数、证据位置和预算。每章最多 8 次研究工具调用、16 次任务更新、1 次审阅返工。章节内部由 Python 循环执行，通过 LangGraph 自定义事件把待办快照发给页面。

| 阶段 | 主要职责 | 边界 |
|---|---|---|
| Part 0 | 确认公司、采集、筛选、建索引 | 总控与工具共同执行 |
| Part 1 | 产品、竞争、治理和公司质地 | 可补读披露、补搜研报、查询三表。提交完成后另行核对摘录和语义 |
| Part 2 | 投资逻辑、增长变量、市场预期 | 在已读材料中检索，单家预测不代表市场共识 |
| Part 3 | 财务验证、估值与假设 | 读取财务记录，缺少投资假设时可标记等待 |
| Part 4 | 短中期风险和反证 | 读取前章摘要及缺口，前章文字不能替代原始证据 |
| Part 5 | 综合结论 | 沿用检索后写作节点，未采用前四章的自主工具循环 |

## State 如何维持可靠性

[ResearchState](langgraph-backend/research_graph.py) 是单次请求内各节点交换数据的约定，也是总控进行监控的重要手段之一。State 维护多个字段，记录着程序运行的过程与状态。节点返回有变化的字段。模型实际看到的是程序放入提示词、工具结果和摘要的部分。没有配置持久化任务检查点，进程重启后无法从中断处自动恢复。

| 字段 | 用途与保障 |
|---|---|
| ticker、company_name、as_of、chapters、skill_version | 固定研究对象、截止日期和本次任务范围 |
| material_buffer、evidence、document_errors | 区分发现、读到和失败，避免把链接当正文或重复尝试同一文件 |
| buffer、temporal_context、retrieval_index | 管理研报、披露、三表、材料分区、时间基准和索引引用 |
| stage、next_action、attempts、last_error、supervisor_events | 控制重试与停止，保留决策记录 |
| thesis_result、financials_result | 两个分支各写自己的字段，汇合时统一追加草稿，避免并发覆盖 |
| chapter_drafts、research_review | 草稿中嵌套任务、工具记录、证据位置和审阅问题 |
| temporal_issues、skill24_ledger | 保存时间疑点与台账骨架。台账存在不等于已经核验 |

## 工作流一 · 获取材料与检索

```mermaid
flowchart TD
    A[确认公司和 T0] --> B[券商目录]
    A --> C[巨潮资讯披露目录]
    B --> D[原始财务数据与质量检查]
    C --> D
    D --> E{是否生成初稿}
    E -->|仅查询| F[返回材料目录及诊断]
    E -->|生成| G[分批解析 PDF 或网页]
    G --> H{可用原文是否满足条件}
    H -->|有未读候选| G
    H -->|需要补搜且尚未尝试| I[联网搜索并核验候选]
    I --> G
    H -->|预算耗尽或仍不足| J[停止并记录原因]
    H -->|通过| K[时间筛选和材料分区]
    K --> L[按需建索引并交给章节]
```

A 股研报目录与巨潮目录并行获取。目录偏少时，查询阶段也可能补搜。通常要求至少四篇已读研报，同机构同日只计一篇，财报和公告另计。仅选择公司章时，存在有效日期的可用证据即可继续，并跳过向量建库。

多章模式下，原文按约 1,200 字符切分并保留位置。Qwen 提供向量，Chroma 保存索引（RAG）。项目采用简化 RAPTOR 思路，先按时间分组，再按余弦相似度聚类，最多两层摘要。摘要用于找到原文，最终引用回到原始位置。未知期间及混合预测段落仍需人工核期。

## 工作流二 · 章节研究与并行交接

```mermaid
flowchart LR
    A[选择章节与载入指引] --> B[建立 TODO]
    B --> C{章节模型决策}
    C -->|查询或更新待办| D[工具执行和证据检查]
    D --> C
    C -->|提交草稿| E[引用与时间检查]
    E --> F[按条件语义审阅]
    F -->|有问题且允许返工| C
    F -->|完成或留有缺口| G[章节结果]
```

Part 1 的 submitted 代表提交验收。程序检查引用是否存在、摘录是否来自原文，再结合模型审阅决定 done 或 blocked。其他章的完成标记没有同等强度的逐项验收。并行分支读取同一份上游材料，未勾选的分支返回空结果。两支汇合后，如果财务章在等待投资假设且投资章有证据位置，系统沿用原预算续跑一次。剩余缺口随结果传给风险章。

## 工作流三 · 初稿、导出与验收

```mermaid
flowchart LR
    A[已选章节完成] --> B[时间一致性检查]
    B --> C[工作台初稿与待复核提示]
    C -->|用户点击下载| D[生成 Word 与财务图表]
    D --> E{Skill 2.4}
    E -->|是| F[生成台账骨架并执行原生校验]
    F --> G[返回文件及审计摘要]
    E -->|否| H[返回文件]
```

2.4 导出使用 [原生校验脚本](skills/research-v2.4/scripts/validate_report.py)。检查结果通过 X-Skill24-Audit 响应头传递。blocked 或 not_run 时仍可下载底稿，不能据此认定通过。Shortcut 已封存，Formualizer 只能检查或重算工作簿副本。B28 所需的完整联动模型及复核留痕、独立验收子图和自动返工闭环尚未实现。

## 目录与维护入口

| 路径 | 内容 |
|---|---|
| [finance/app](finance/app) | Next.js 路由，workspace 是研究页面，api 是前端代理，根页面是站点入口 |
| [finance/components](finance/components) | 界面组件，主要改动入口为 [research-mvp.tsx](finance/components/research-mvp.tsx) |
| [finance/lib](finance/lib) | 请求、校验、章节配置及通用页面逻辑 |
| [finance/public](finance/public) | 静态资源及模板图标 |
| [finance/tests](finance/tests) | 前端 API 集成测试和模拟服务，日常启动无需运行模拟服务 |
| [langgraph-backend](langgraph-backend) | app.py 接口层，research_graph.py 主图和 State，supervisor.py 路由策略，company_agent.py 章节循环，company_tools.py 补充材料 |
| [providers](langgraph-backend/providers) | AKShare、东方财富、巨潮、SEC 以及券商目录合并 |
| [tools](langgraph-backend/tools) | 检索、线索核验、正文解析、Choice、财务记录、图表、工作簿和 Word 导出接口 |
| 后端其余模块 | documents.py 解析原文，financial_evidence.py 转换三表，evidence_buffer.py 分区，temporal.py 时间规则，research_rag.py 聚类检索，qwen_embeddings.py 向量服务，llm.py 模型调用 |
| 后端 Skill 适配 | skills.py 加载指南，citations.py 处理引用，skill24_compliance.py 组织台账及校验，shortcut_adapter.py 探测本地前提条件 |
| [后端 tests](langgraph-backend/tests) | 数据源、证据与时间、Agent、并行图、流式响应、导出和门禁回归测试 |
| 后端 output | 本地工作簿和调试产物，按需创建，不提交 Git |
| [skills](skills) | 三套可切换的团队写作规范。1.0 仅需 references，2.0 和 2.4 另有总编排 SKILL.md |
| [2.4 资源](skills/research-v2.4) | references 存分章规则，scripts 存校验、图表、模板与模型工具，_fixtures 存回归测试工作簿 |

项目自带 Skill 快照，修改以包内文件为准。运行产生的 .venv、node_modules、.next、.research_index 和本机 .env.local 不随包交付。

## 本地启动

以下命令使用 Windows PowerShell，建议 Python 3.11、Node.js 22 和 npm。将 ZIP 完整解压，进入同时包含 README.md、finance、langgraph-backend、skills 的目录。两个终端都从这里开始。

### 首次安装

后端依赖和版本范围见 [requirements.txt](langgraph-backend/requirements.txt)，前端依赖见 [package.json](finance/package.json) 和 [锁文件](finance/package-lock.json)。下面的命令会创建 .venv 并安装 node_modules。首次启动 Next.js 会自动生成 .next，无须从其他组员的机器复制。

| 想先跑什么 | 需要配置什么 |
|---|---|
| 打开页面、检查服务、查询 A 股公开资料 | 先复制两个配置模板，保留前端后端地址。基础查询无需模型密钥，在线数据源仍需网络可用 |
| 仅勾选第一章「公司质地与竞争格局」生成初稿 | 配置 DeepSeek 的 DEEPSEEK_API_KEY，该模式跳过向量索引 |
| 选择其他任一章节或多章生成 | 另需阿里云百炼 DASHSCOPE_API_KEY 和对应地域 DASHSCOPE_BASE_URL |
| 启用博查中文补搜 | 另填 BOCHA_API_KEY，按需配置 |

复制 [后端密钥模板](.env.example) 和 [前端地址模板](finance/.env.example) 后编辑各自的 .env.local。若只试运行公司章，可先留空百炼和博查密钥。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\langgraph-backend\requirements.txt
npm --prefix finance ci
if (!(Test-Path .env.local)) { Copy-Item .env.example .env.local }
if (!(Test-Path finance\.env.local)) { Copy-Item finance\.env.example finance\.env.local }
```

在根目录 .env.local 填写自己的服务配置，每行 KEY=value，值不用引号。finance/.env.local 只需要指向后端。密钥不进前端，不随交接包分发。

| 配置项 | 位置与使用条件 |
|---|---|
| DEEPSEEK_API_KEY | 根目录。章节写作、模型决策和摘要使用 |
| DASHSCOPE_API_KEY、DASHSCOPE_BASE_URL | 根目录。多章索引需要百炼向量接口，地址要匹配账号地域，程序自动追加 /embeddings |
| BOCHA_API_KEY | 根目录。需要中文联网补搜时填写，缺失会限制补充材料 |
| RESEARCH_ADAPTER_BASE_URL | finance/.env.local，默认 http://127.0.0.1:4321 |
| RESEARCH_SOURCE | 后端终端设置为 akshare，供兼容接口使用。研究主图直接调用数据源 |
| RESEARCH_WEB_SEARCH、SEC_USER_AGENT | 可选系统环境变量。前者设为 1 开启准备阶段额外网页查询，后者用于 SEC 请求标识 |

Choice SDK 及授权属于可选配置，现有接口只查询两项指标。部分东方财富 PDF 的浏览器回退需要本机 Chrome，可在后端终端配置 RESEARCH_BROWSER_PATH 指向 chrome.exe。

### 终端一 · 启动后端

```powershell
$env:RESEARCH_SOURCE = "akshare"
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir langgraph-backend --host 127.0.0.1 --port 4321
```

保持终端运行。访问 [健康检查](http://127.0.0.1:4321/health) 应返回 status 为 ok。[接口文档](http://127.0.0.1:4321/docs) 用于调试。健康检查不验证模型额度、数据源权限或网络。

### 终端二 · 启动工作台

```powershell
npm --prefix finance run dev -- --hostname 127.0.0.1 --port 3000
```

打开 **[AI 投研工作台](http://127.0.0.1:3000/workspace)**。先输入 600176 查询材料，查看数据源状态和披露日期。再只勾选公司章，选择 Skill 2.4 生成初稿，核对正文角标与任务状态。最后再试多章并行和 Word 导出。终止两个服务时分别按 Ctrl+C。

### 自检与排错

从项目根目录运行后端测试和前端类型检查。测试使用本地样例及模拟服务，不能替代真实 API 联调。

```powershell
Push-Location langgraph-backend
..\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests
Pop-Location
npm --prefix finance run typecheck
```

| 现象 | 优先检查 |
|---|---|
| 只看到 JSON | 4321 是接口，工作台在 3000/workspace |
| 前端提示服务未配置 | 检查 finance/.env.local，修改后重启前端 |
| 能查资料但无法生成 | 检查根目录密钥、日期有效性、合格研报篇数与总控记录 |
| 单章可用，多章索引失败 | 检查百炼地址、地域、额度和索引目录写入权限 |
| 无法加载章节或绘图 | 保持 skills 目录层级，检查是否设置了指向旧目录的 RESEARCH_SKILL_DIR、RESEARCH_SKILL_V2_DIR、RESEARCH_SKILL_V24_DIR |
| 报告可以下载但显示阻断 | 先读校验摘要、补齐证据和模型，再人工复核。文件生成成功不表示验收通过 |

组员接手后建议先做一次带真实数据的跨章回归，记录每章证据覆盖和未解决任务，再推进三表建模、逐句溯源和校验后的定向返工。
