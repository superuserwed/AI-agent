import { before, after, test } from "node:test";
import { createRequire } from "node:module";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { setTimeout as sleep } from "node:timers/promises";
import { once } from "node:events";
import { startFixture } from "./fixture-server.mjs";

const ticker = "TEST-" + randomUUID();
const company = { ticker, name: "联调-" + randomUUID(), industry: null, sample: Math.floor(Math.random() * 90000 + 1000) };
const token = randomUUID();
let fixture, app, base;
async function startApp(adapter = "") {
  const socket = createServer().listen(0, "127.0.0.1");
  await once(socket, "listening");
  const port = socket.address().port;
  await new Promise(resolve => socket.close(resolve));
  const url = "http://127.0.0.1:" + port;
  const child = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", String(port)], {
    env: { ...process.env, RESEARCH_ADAPTER_BASE_URL: adapter, RESEARCH_ADAPTER_TOKEN: token },
    stdio: "ignore", windowsHide: true,
  });
  for (let n = 0; n < 100; n++) {
    if (child.exitCode !== null) throw Error("Next.js 启动失败，请先构建项目。");
    try {
      if ((await fetch(url + "/api/research/companies")).status === 405) return { child, url };
    } catch { /* server starting */ }
    await sleep(100);
  }
  child.kill(); throw Error("Next.js 启动超时。");
}
async function stopApp(child) {
  if (!child || child.exitCode !== null) return;
  const stopped = once(child, "exit");
  child.kill(); await stopped;
}
const post = (op, input, url = base) => fetch(url + "/api/research/" + op, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input),
});
async function success(op, input) {
  const res = await post(op, input);
  const data = await res.json();
  assert.equal(res.status, 200, JSON.stringify(data));
  return data;
}
before(async () => {
  fixture = await startFixture({ companies: [company], token, async handle(op, input) {
    if (op === "companies" && input.query === "slow") {
      await sleep(700); return { body: [{ ticker: "OLD", name: "过期公司", industry: null }] };
    }
    if (op === "companies" && input.query === "busy") return { status: 503, body: {} };
    if (op === "materials" && input.ticker === "WRONG") return { body: [{ source: { ticker }, reason: "" }] };
    if (op === "followup" && input.question === "invalid") return {
      body: { text: "越界引用", status: "verified", sourceIds: ["foreign"] },
    };
  } });
  app = await startApp(fixture.url); base = app.url;
});
after(async () => {
  await stopApp(app?.child);
  if (fixture) { fixture.server.closeAllConnections(); await new Promise(r => fixture.server.close(r)); }
});

test("真实 HTTP 五步传递动态标的、筛选、补充事实、章节与引用", async () => {
  const [hit] = await success("companies", { query: company.name });
  assert.equal(hit.ticker, ticker);
  const docs = await success("materials", { ticker: hit.ticker });
  assert.equal(docs.length, 2);
  const filtered = await success("materials", { ticker, kind: "financial-report", from: "2025-04-01", until: "2025-04-01" });
  assert.deepEqual(filtered, [docs[0]]);
  const manual = { field: "测试手工指标", value: randomUUID(), period: null, basis: null, unit: null,
    sourceId: "manual-" + randomUUID(), excerpt: "测试附注", locator: "表 2" };
  const scope = { ticker, sourceIds: [docs[0].source.sourceId, manual.sourceId] };
  const chapters = [{ title: "接口测试章节", depth: "deep" }];
  const result = await success("integrate", { ...scope, chapters, supplementalFacts: [manual] });
  assert.equal(result.facts[0].value, company.sample);
  assert.deepEqual(result.facts[1], manual);
  const sections = await success("draft", { ...scope, chapters, ...result });
  assert.equal(sections[0].title, chapters[0].title);
  assert.ok(sections[0].paragraphs[1].text.includes(manual.value));
  assert.deepEqual(sections[0].paragraphs[1].sourceIds, [manual.sourceId]);
  const question = randomUUID();
  const reply = await success("followup", { ...scope, question, sections });
  assert.ok(reply.text.includes(question)); assert.deepEqual(reply.sourceIds, scope.sourceIds);
});

test("空公司和筛选无材料返回空数组", async () => {
  assert.deepEqual(await success("companies", { query: "不存在" }), []);
  assert.deepEqual(await success("materials", { ticker, from: "2030-01-01" }), []);
});
test("错误日期、越界事实和未知操作在调用上游前拦截", async () => {
  const count = fixture.calls.length;
  for (const body of [{ ticker, from: "2025-02-30" }, { ticker, from: "2026-05-01", until: "2026-04-01" }])
    assert.equal((await post("materials", body)).status, 400);
  assert.equal((await post("integrate", { ticker, sourceIds: [], supplementalFacts: [{ sourceId: "foreign" }] })).status, 400);
  assert.equal((await post("unknown", {})).status, 404);
  assert.equal(fixture.calls.length, count);
});
test("上游故障、错误回包和越界引用显式返回错误", async () => {
  assert.equal((await post("companies", { query: "busy" })).status, 503);
  assert.equal((await post("materials", { ticker: "WRONG" })).status, 502);
  const bad = await post("followup", { ticker, sourceIds: [], sections: [], question: "invalid" });
  assert.equal(bad.status, 502); assert.equal((await bad.json()).error.code, "INVALID_OUTPUT");
});
test("未配置适配地址时不回退到任何样本", async () => {
  const unconfigured = await startApp();
  try {
    const res = await post("companies", { query: "宁德时代" }, unconfigured.url);
    assert.equal(res.status, 501); assert.equal((await res.json()).error.code, "NOT_CONFIGURED");
  } finally { await stopApp(unconfigured.child); }
});


test("浏览器操作：联想竞态、材料选择、重新归集、下载与追问", {
  skip: !process.env.RESEARCH_BROWSER_TEST,
}, async () => {
  const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || "playwright");
  const browser = await chromium.launch({
    ...(process.env.CHROME_PATH && { executablePath: process.env.CHROME_PATH }), headless: true,
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 960 } });
    page.setDefaultTimeout(8000);
    await page.goto(base + "/workspace");
    const button = name => page.getByRole("button", { name, exact: true });
    await button("下一步").click();
    const search = page.getByRole("combobox");
    await search.fill("slow");
    await page.waitForRequest(r => r.url().endsWith("/companies") && r.postDataJSON()?.query === "slow");
    await search.fill(company.name);
    const option = page.getByRole("option").filter({ hasText: company.name });
    await option.waitFor();
    await sleep(750);
    assert.equal(await page.getByText("过期公司", { exact: true }).count(), 0);
    await option.click(); await button("下一步").click();
    await page.getByText(company.name + "测试财报", { exact: true }).waitFor();
    await button("研报").click();
    const research = page.locator(".doc-row").filter({ hasText: company.name + "测试研报" });
    await research.getByRole("checkbox").uncheck();
    await button("全部").click();
    await page.getByText(company.name + "测试财报", { exact: true }).waitFor();
    assert.equal(await research.getByRole("checkbox").isChecked(), false);
    await button("下一步").click();
    await page.getByText(String(company.sample) + " 万元 FY2025 测试口径").waitFor();
    await button("补充材料").click();
    const marker = randomUUID();
    await page.getByRole("textbox", { name: "字段", exact: true }).fill("浏览器测试指标");
    await page.getByRole("textbox", { name: "值", exact: true }).fill(marker);
    await page.getByRole("textbox", { name: "来源", exact: true }).fill("测试附件第 1 页");
    await button("加入材料").click();
    await page.getByText(marker, { exact: true }).waitFor();
    const repeat = page.waitForResponse(r => r.url().endsWith("/integrate") && r.status() === 200);
    await button("重新归集").click(); await repeat;
    await button("生成初稿").click();
    await page.locator("article").getByText(marker, { exact: false }).first().waitFor();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: /导出初稿/ }).click();
    const file = await download;
    assert.ok(file.suggestedFilename().includes(ticker));
    const markdown = await readFile(await file.path(), "utf8");
    assert.ok(markdown.includes(company.name) && markdown.includes(marker));
    assert.ok(!markdown.includes(company.name + "测试研报"));
    await page.getByRole("textbox", { name: "追问AI" }).fill("核查这个字段");
    await button("发送").click();
    await page.getByRole("log").getByText(company.name + "测试答复 · 核查这个字段", { exact: false }).waitFor();
    await page.getByRole("button", { name: /输入标的/ }).click();
    await search.fill("不存在");
    await page.getByText("暂无匹配公司").waitFor();
    assert.equal(await button("下一步").isEnabled(), false);
  } finally { await browser.close(); }
});
