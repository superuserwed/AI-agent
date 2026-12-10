# AI 智能投研助手

FIN6127 小组项目。工作台将一次个股研究拆成五步：选择产出章节、搜索公司、筛选财报和研报、核对材料、生成研究初稿。用户可以补充有出处的事实，在初稿中查看引用、追问 AI，并导出 Markdown。

**仓库中所有应用代码、服务端接口和测试都在 [finance/](finance/) 下。** 根目录放项目介绍和[后端架构 PRD](AI投研工具_后端架构_PRD_章节化.md)。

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

## 开发与测试

以下命令均在 `finance/` 中执行：

| 命令 | 用途 |
| --- | --- |
| `npm run typecheck` | 检查 TypeScript 类型 |
| `npm run test:api` | 构建应用，自动启动临时服务，测试五个接口的数据传递和异常响应。默认跳过可选浏览器用例 |
| `npm run build`，随后 `npm start` | 构建并启动生产版网页，数据接口仍需配置适配服务 |

修改工作台交互、接口校验或测试数据时，可从[应用目录说明](finance/README.md)找到对应文件。
