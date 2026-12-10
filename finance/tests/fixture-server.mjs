// Isolated HTTP provider for integration tests. All values are synthetic.
import { createServer } from "node:http";
import { pathToFileURL } from "node:url";

export function startFixture({ port = 0, companies, token, handle } = {}) {
  companies ??= [{ ticker: "TEST001", name: "接口联调公司", industry: "测试行业" }];
  const calls = [];
  function respond(op, input) {
    if (op === "companies") return companies.filter(c =>
      [c.ticker, c.name].some(v => v.toLowerCase().includes(input.query.toLowerCase())));
    const company = companies.find(c => c.ticker === input.ticker);
    if (!company) throw new Error("Unknown test company");
    const documents = ["financial-report", "research-report"].map((kind, i) => ({
      source: { sourceId: company.ticker + "-" + kind, ticker: company.ticker, kind,
        title: company.name + (i ? "测试研报" : "测试财报"), publisher: "测试机构", published: i ? "2025-09-01" : "2025-04-01",
        retrievedAt: "2025-10-01T00:00:00Z", url: null, fileId: null },
      reason: i ? "用于测试行业对照" : "用于测试财务分析",
    }));
    if (op === "materials") return documents.filter(({ source: s }) =>
      (!input.kind || input.kind === s.kind) && (!input.from || s.published >= input.from) &&
      (!input.until || s.published <= input.until));
    if (op === "integrate") return {
      facts: [...documents.filter(d => input.sourceIds.includes(d.source.sourceId)).map(d => ({
        field: "联调指标", value: company.sample ?? 17, unit: "万元", period: "FY2025", basis: "测试口径",
        sourceId: d.source.sourceId, locator: "测试表第 1 行", excerpt: "仅供接口测试",
      })), ...input.supplementalFacts], missing: ["待核实字段"], conflicts: [],
    };
    const finding = (message, ids) => ({ text: message, sourceIds: ids, status: "needs-review" });
    if (op === "draft") return input.chapters.map((c, i) => ({
      id: "chapter-" + i, title: c.title,
      paragraphs: input.facts.map(f => finding(company.name + " · " + f.field + "：" + f.value, [f.sourceId])),
      subsections: c.depth === "brief" ? [] : [{ id: "detail-" + i, title: "测试明细", paragraphs: [] }],
    }));
    if (op === "followup") return finding(company.name + "测试答复 · " + input.question, input.sourceIds);
    throw new Error("Unknown operation");
  }
  const server = createServer(async (req, res) => {
    try {
      const op = req.url.slice(1);
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      const input = JSON.parse(Buffer.concat(chunks).toString());
      calls.push({ op, input });
      if (token && req.headers.authorization !== "Bearer " + token) {
        res.writeHead(401).end(); return;
      }
      const override = await handle?.(op, input);
      res.writeHead(override?.status ?? 200, { "content-type": "application/json" });
      res.end(JSON.stringify(override ? override.body : respond(op, input)));
    } catch {
      res.writeHead(400).end();
    }
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () => resolve({ calls, server,
      url: "http://127.0.0.1:" + server.address().port }));
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const fixture = await startFixture({ port: Number(process.env.PORT || 4319) });
  console.log("Synthetic research adapter:", fixture.url);
}
