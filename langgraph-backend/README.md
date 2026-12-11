# LangGraph 研究适配服务

保留现有工作台的五个 POST 接口，使用 LangGraph 调用配置的研究数据服务。当前图只有一个服务调用节点：这是一条可运行的接入链路，并不具备独立模型推理或真实金融数据能力。

在项目根目录创建环境并安装：

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r langgraph-backend\requirements.txt
```

本地演示需要三个终端：

1. 在 `finance` 运行 `npm ci`，然后运行 `npm run fixture:api`。
2. 在项目根目录设置 `$env:RESEARCH_PROVIDER_BASE_URL='http://127.0.0.1:4319'`，运行 `.\.venv\Scripts\python -m uvicorn app:app --app-dir langgraph-backend --port 4321`。
3. 在 `finance` 设置 `$env:RESEARCH_ADAPTER_BASE_URL='http://127.0.0.1:4321'`，运行 `npm run dev`，打开 `/workspace`，搜索 `TEST001`。

演示源为合成数据，不代表真实公司或模型生成。接入真实服务时替换 `RESEARCH_PROVIDER_BASE_URL`，可选配置 `RESEARCH_PROVIDER_TOKEN`；模型和东方财富连接器尚待接入。

## 真实研报推荐 MVP

安装依赖后，在项目根目录运行：

```powershell
$env:RESEARCH_SOURCE='akshare'
.\.venv\Scripts\python -m uvicorn app:app --app-dir langgraph-backend --port 4321
```

另一个终端在 `finance` 安装依赖，设置 `$env:RESEARCH_ADAPTER_BASE_URL='http://127.0.0.1:4321'` 后运行 `npm run dev`，打开 `/workspace`，输入六位 A 股代码（如 `600519`），选择该公司并进入研报推荐。支持名称检索的上游代码表可能不稳定，优先使用六位代码。当前只接公司和研报两个操作；财报、归集和生成尚未接入真实服务。

研报来自 AKShare 的东方财富个股研报接口：默认选最近 365 天，优先指定机构，再按日期排序，最多八篇。机构名单只是可调整的启发式规则，不是机构质量评级。返回的是标题、机构、日期和 PDF 链接；不代表 PDF 已验证可访问或有全文使用权限。实时访问上游，失败时返回错误，不自动使用合成数据。

## 标的到材料缓冲区的 Graph

启动真实数据服务后，调用 `POST /research/run`，例如：

```powershell
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:4321/research/run' -ContentType 'application/json' -Body '{"ticker":"600519"}' | ConvertTo-Json -Depth 8
```

请求只需六位代码，可选 `company_name`（提供时核对）和 `depth`。Graph 使用北京时间的当天作为 `as_of`，先确认标的再调用 Tool 1，将结果放入 `material_buffer`。`chapters` 是空占位。Buffer 为本次请求的内存状态和响应，不跨请求保存、不会下载 PDF 正文；后续选择材料或断点恢复需要单独接入会话存储。没有结果时状态为 `no_materials`，上游失败明确报错。

## LLM 调用接口

图节点可调用 `llm.generate_text(messages=[...], tier="flash")`，也可用 `tier="pro"`。该异步函数分别调用 `deepseek-flash` 和 `deepseek-v4-pro`，默认 temperature 0.3、max_tokens 512。API Key 从 `DEEPSEEK_API_KEY` 环境变量或项目根目录 `.env.local` 读取；两个模型均已进行短请求联通。当前图暂未调用模型，研报正文读取和生成节点尚待实现。

## 研究 Skill 加载

`skills.list_chapters()` 只返回五章 ID 与名称；`skills.load_chapter_skill(id)` 按需加载对应原始章节参考和统一溯源手册。默认读取工作区 `研报skills1.0/references`，部署时可设置 `RESEARCH_SKILL_DIR` 指向该目录。章节 Markdown 是参考指南，包含写作示例和图表要求；生成节点将其作为方法指导而非事实来源，并以当前文字版 MVP 与现有证据为准。

生成初稿可向 `/research/run` 传入 `generate_draft: true` 和可选 `chapters`（`company`, `thesis`, `financials`, `risks`, `conclusion`）。Graph 尝试读取最多三份研报的前八页，再逐章加载对应 Skill 和正文片段、调用 Flash。每章携带前面章节的限长摘录供保持一致，但摘录不是证据；返回的引用只检查来源 ID 和页码是否存在，语义正确性仍需人工核对。PDF 读取失败会记入 `document_errors`，无正文时返回 `no_evidence`，不生成正文。每次运行仅保存在本次响应，页面接口尚未接线。

东方财富 PDF 在普通 HTTP 返回脚本时，会使用本机 Chrome 正常访问后再次请求。Windows 默认查找 `C:\Program Files\Google\Chrome\Application\chrome.exe`，其他环境设置 `RESEARCH_BROWSER_PATH` 指向已安装的 Chromium 浏览器。服务器可能仍要求交互式验证或拒绝访问，失败会记录在 `document_errors`。

Graph 的研报目录并行查询东方财富（通过 AKShare）和新浪财经，记录每个来源的状态并合并去重。新浪当前仅检索研报目录和详情页链接，PDF 正文解析器尚不支持新浪详情页。Tushare 研报接口需独立权限，未配置；Yahoo 免费分析师评级并非 A 股券商研报目录，因此未将评级伪装为研报。查询结果不足时会显示各来源状态。


## Skill 版本选择（当前 MVP）

`POST /research/run` 可传 `skill_version` 为 `1.0` 或 `2.0`，省略时为 1.0。前端左侧可选择。1.0 默认读取工作区 `研报skills1.0/references`，可通过 `RESEARCH_SKILL_DIR` 指定；2.0 默认读取 `skills2.0/references`，可通过 `RESEARCH_SKILL_V2_DIR` 指定其 references 目录，并在父目录放置 `SKILL.md`。当前 2.0 仅把总编排、ch0、章节和来源手册作为指南提供给写作节点，其台账、跳转构建和门禁脚本未执行，初稿必须人工复核。Skill 文件在项目外，部署需要显式复制并设置路径。
