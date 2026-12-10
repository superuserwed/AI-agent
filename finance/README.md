# 个股研究工作台 · 应用目录

本目录是 Next.js 应用根目录。`npm ci`、`npm run dev` 和 `npm run test:api` 都在这里执行。首次运行完整演示请按[仓库首页的双终端启动步骤](../README.md#第一次运行-demo)操作。

| 路径 | 用途 |
| --- | --- |
| `app/page.tsx`、`app/workspace/page.tsx` | 首页与工作台路由 |
| `components/research-studio.tsx` | 五步交互、材料选择、研究初稿及追问 |
| `lib/research-api.ts`、`lib/research-validation.ts` | 五个操作的 TypeScript 契约及服务端运行时校验 |
| `app/api/research/[operation]/route.ts` | 校验请求、调用组内适配服务、校验响应 |
| `lib/research-draft.ts` | 将当前初稿导出为 Markdown |
| `tests/fixture-server.mjs` | 可独立启动的合成数据服务 |
| `tests/research-api.test.mjs` | HTTP 联调测试与可选浏览器流程测试 |

负责数据源或 Agent 的同学请阅读[接口交接文档](投研工作台接口交接.md)，其中包含入参、返回值、来源引用约定以及真实账号联调步骤。
