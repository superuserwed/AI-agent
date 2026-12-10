# AI 智能投研助手

FIN6127 小组项目。工作台将一次个股研究拆成五步：选择产出章节、搜索公司、筛选财报和研报、核对材料、生成研究初稿。用户可以补充有出处的事实，在初稿中查看引用、追问 AI，并导出 Markdown。

**仓库中所有应用代码、服务端接口和测试都在 [finance/](finance/) 下。** 根目录放项目介绍和[后端架构 PRD](AI投研工具_后端架构_PRD_章节化.md)。

## 工作台可以做什么

工作台面向需要把财报、券商研报和手工记录整理成个股研究初稿的用户。一次研究围绕一个标的：先确定要回答的问题，再选材料，最后沿正文引用核对依据。

| 步骤 | 用户操作 | 传给下一步的内容 |
| --- | --- | --- |
| 1 · 选产出物 | 从公司质地、投资逻辑、财务估值、风险因素、核心结论中选章，逐章设置深度或简洁 | 有顺序的章节清单和深度 |
| 2 · 输入标的 | 输入公司名或代码，从联想结果选定公司 | `companies` 返回候选；所选 `ticker` 标识本次研究的公司 |
| 3 · 推荐材料 | 按日期、财报或研报筛选，查看推荐理由并勾选材料 | `materials` 返回材料及理由；勾选后用 `sourceId` 引用每份材料 |
| 4 · 整合材料 | 查看事实、缺口和冲突，也可手工录入字段、值、出处后重新归集 | `integrate` 返回事实、缺口和冲突，连同选章一起用于生成 |
| 5 · 产出初稿 | 按目录阅读、点引用核对材料，围绕当前稿追问，或下载 Markdown | `draft` 返回章节树；`followup` 接收当前正文、问题和来源集合，返回带引用的回答 |

当前页面在浏览器内保存本轮选择和追问，刷新后会重置。要保留研究初稿，可在第五步导出；导出文件包含正文、引用和材料清单，追问记录留在页面中。

## 第一次运行 Demo

准备 Git、Node.js 22 LTS 或 24 LTS，以及随 Node.js 安装的 npm。以下命令适用于 Windows PowerShell，无需安装 pnpm。

**终端一：安装依赖，启动测试数据服务。** 已有本地项目的同学可以直接打开项目中的 `finance` 文件夹，从 `npm ci` 开始。

```powershell
git clone https://github.com/superuserwed/AI-agent.git
cd AI-agent/finance
npm ci
npm run fixture:api
```

看到 `Synthetic research adapter: http://127.0.0.1:4319` 后，保持这个终端运行。

**终端二：在同一个 `finance` 文件夹中打开 PowerShell，启动网页。**

```powershell
$env:RESEARCH_ADAPTER_BASE_URL = "http://127.0.0.1:4319"
npm run dev
```

打开[首页](http://localhost:3000/)或[个股研究工作台](http://localhost:3000/workspace)。如果 3000 端口已被占用，使用终端打印的 Local 地址。

**试走一遍：** 选好章节并点击「下一步」，搜索 **接口联调公司** 或 **TEST001**，点选候选公司。勾选材料后进入归集页，点击「生成初稿」，即可查看正文、追问或下载文件。测试服务只提供合成样本，无需 API Key。结束演示时在两个终端分别按 Ctrl+C。

## 当前接入进度

页面通过 Next.js 服务端向组内适配服务发送五种 POST 请求：`companies`、`materials`、`integrate`、`draft`、`followup`。上面的启动方式会让这些请求进入本地测试服务。仅启动网页也能浏览首页和工作台；未配置适配地址时，查询会返回 `501 NOT_CONFIGURED`。

正式接入时，将 `finance/.env.local` 中的 `RESEARCH_ADAPTER_BASE_URL` 设为组内适配服务地址，按需配置 `RESEARCH_ADAPTER_TOKEN`。若终端里仍设置着测试地址，先关闭该终端，再重新启动网页。东方财富取数和 WorkBuddy 企业 Agent 的授权调用仍需在组内适配服务实现，并用真实账号验证。接口字段、官方开发资料和验收步骤见[投研工作台接口交接](finance/投研工作台接口交接.md)。

## 项目架构

```mermaid
flowchart TD
    UI["浏览器 · React 五步工作台"] -->|"同源 POST /api/research/{operation}"| API["Next.js 服务端路由"]
    API -->|"按 RESEARCH_ADAPTER_BASE_URL 转发"| Adapter["组内 HTTP 适配服务"]
    Adapter -->|"本地演示"| Fixture["独立测试服务 · 合成材料与回答"]
    Adapter -.->|"正式接入待实现"| Agent["WorkBuddy 企业 Agent"]
    Agent -.->|"授权连接器"| EastMoney["东方财富妙想"]
    API -->|"校验后的 JSON"| UI
    UI -->|"导出当前章节树"| MD["Markdown 初稿"]
```

图中的适配服务由配置地址决定。运行本地 Demo 时，监听 4319 端口的测试服务直接实现五个操作。正式部署时由组内后端实现同一组操作，负责供应商鉴权、取数、归集和模型调用。浏览器始终请求 Next.js 的同源路由。

### 模块职责与代码入口

| 想改什么 | 从哪里开始 | 模块负责什么 |
| --- | --- | --- |
| 首页和导航 | [首页路由](finance/app/page.tsx) · [Hero](finance/components/hero.tsx) · [StudioHeader](finance/components/studio-header.tsx) | 组合动态首屏、导航和主题切换 |
| 工作台流程与选章 | [工作台入口](finance/app/workspace/page.tsx) · [ResearchStudio](finance/components/research-studio.tsx) · [章节配置](finance/lib/research-chapters.ts) | 保存当前标的、材料选择和研究状态，按步骤触发请求，渲染目录、正文和追问 |
| 页面请求与重试 | [查询 Hook](finance/components/use-research-query.ts) · [HTTP 客户端](finance/lib/research-request.ts) | 发送请求，取消失效查询，展示加载和错误状态；快速输入时避免旧候选覆盖新结果 |
| HTTP 转发与校验 | [服务端路由](finance/app/api/research/%5Boperation%5D/route.ts) · [接口类型](finance/lib/research-api.ts) · [运行时校验](finance/lib/research-validation.ts) | 检查入参，服务端读取适配地址及凭据，转发五个操作，检查返回结构、章节及引用 |
| 报告导出 | [Markdown 导出](finance/lib/research-draft.ts) | 将页面正在展示的章节树和材料清单序列化为文件，导出时无需再次调用模型 |
| 测试与联调 | [测试服务](finance/tests/fixture-server.mjs) · [集成测试](finance/tests/research-api.test.mjs) | 前者独立提供合成数据；后者通过 HTTP 验证五个操作、异常响应和引用范围，并提供可选浏览器用例 |

### 新成员如何接手

- **负责前端**：先按上面的启动步骤走通 `TEST001`。以推荐材料为例，在工作台切换财报／研报，打开浏览器 Network 查看 `/api/research/materials` 的请求和返回，再到 `ResearchStudio` 找到对应渲染逻辑。
- **负责数据源**：先实现组内 `/companies` 和 `/materials`。用带前导零的股票代码测试，给每份材料稳定的 `sourceId` 并保存可回查的出处。交接文档列出了妙想工具、授权方式和真实样本。
- **负责 Agent**：按所选 `sourceIds` 取回证据，实现 `/integrate`、`/draft`、`/followup`。用同一个标的从初稿中选一条结论，核对引用是否能回到选中的材料，再核对追问是否沿用当前稿。字段示例和真实账号验收步骤见[接口交接文档](finance/投研工作台接口交接.md)。

## 开发与测试

以下命令均在 `finance/` 中执行：

| 命令 | 用途 |
| --- | --- |
| `npm run typecheck` | 检查 TypeScript 类型 |
| `npm run test:api` | 构建应用，自动启动临时服务，测试五个接口的数据传递和异常响应。默认跳过可选浏览器用例 |
| `npm run build`，随后 `npm start` | 构建并启动生产版网页，数据接口仍需配置适配服务 |

修改工作台交互、接口校验或测试数据时，可从[应用目录说明](finance/README.md)找到对应文件。
