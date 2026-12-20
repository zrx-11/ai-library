"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const pluginDir = path.join(__dirname, "..", "integrations", "learnharness-plugin", "dist");
const backendFile = path.join(pluginDir, "backend.cjs");

function loadPlugin(dataDir) {
  const handles = new Map();
  const instructions = [];
  const toolContributions = [];
  const ctx = {
    manifest: JSON.parse(fs.readFileSync(path.join(pluginDir, "manifest.json"), "utf8")),
    directory: pluginDir,
    dataDirectory: dataDir,
    signal: new AbortController().signal,
    cleanup() {},
    handle(name, fn) {
      handles.set(name, fn);
      return () => handles.delete(name);
    },
    registerInstructions(contribution) {
      instructions.push(contribution);
      return () => {};
    },
    registerTools(contribution) {
      toolContributions.push(contribution);
      return () => {};
    },
  };
  delete require.cache[require.resolve(backendFile)];
  require(backendFile).activate(ctx);
  assert.equal(toolContributions.length, 1);
  const tools = toolContributions[0].create({ chatId: "test-chat", agent: "teacher" });
  return { handles, instructions, tools, contributions: toolContributions };
}

test("manifest follows LearnHarness plugin API v1 layout", () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(pluginDir, "manifest.json"), "utf8"));
  assert.equal(manifest.apiVersion, 1);
  assert.equal(manifest.id, "zhishu-library");
  assert.match(manifest.version, /^\d+\.\d+\.\d+$/);
  assert.match(manifest.minAppVersion, /^\d+\.\d+\.\d+$/);
  assert.equal(manifest.main, "main.js");
  assert.equal(manifest.backend, "backend.cjs");
  assert.equal(manifest.styles, "styles.css");
  for (const file of [manifest.main, manifest.backend, manifest.styles]) {
    assert.ok(fs.existsSync(path.join(pluginDir, file)), `missing ${file}`);
  }
});

test("backend registers expected agents, instruction and tools", () => {
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "zhishu-plugin-"));
  const { instructions, tools, contributions } = loadPlugin(dataDir);
  assert.deepEqual(contributions[0].agents, ["prober", "teacher", "practice"]);
  assert.equal(instructions.length, 1);
  assert.deepEqual(instructions[0].agents, ["prober", "teacher", "practice"]);
  assert.match(instructions[0].text, /zhishu_list_books/);
  assert.match(instructions[0].text, /只读/);
  assert.deepEqual(
    tools.map((tool) => tool.name),
    ["zhishu_list_books", "zhishu_search_library", "zhishu_get_page_text", "zhishu_read_item"]
  );
  for (const tool of tools) {
    assert.equal(tool.parameters.type, "object");
    assert.equal(typeof tool.execute, "function");
  }
});

test("config stays on loopback and never returns saved password", () => {
  delete process.env.AILIB_URL;
  delete process.env.AILIB_PASSWORD;
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "zhishu-plugin-"));
  const { handles } = loadPlugin(dataDir);
  const getConfig = handles.get("get-config");
  const saveConfig = handles.get("save-config");

  const initial = getConfig({});
  assert.equal(initial.baseUrl, "http://127.0.0.1:5077");
  assert.equal(initial.passwordSet, false);

  assert.throws(
    () => saveConfig({ baseUrl: "http://example.com:5077" }),
    /只允许连接本机/
  );
  assert.throws(
    () => saveConfig({ baseUrl: "ftp://127.0.0.1:5077" }),
    /只支持 http/
  );
  assert.throws(
    () => saveConfig({ baseUrl: "http://user:pass@127.0.0.1:5077" }),
    /不要包含用户名或密码/
  );

  const fake = require("node:crypto").randomUUID();
  const saved = saveConfig({ baseUrl: "http://127.0.0.1:5999/", password: fake });
  assert.equal(saved.baseUrl, "http://127.0.0.1:5999");
  assert.equal(saved.passwordSet, true);
  assert.equal(saved.passwordSource, "saved");
  assert.equal(JSON.stringify(saved).includes(fake), false);

  const creds = fs.readFileSync(path.join(dataDir, "credentials.json"), "utf8");
  assert.equal(JSON.parse(creds).password, fake);

  const cleared = saveConfig({ clearPassword: true });
  assert.equal(cleared.passwordSet, false);
  assert.equal(getConfig({}).passwordSet, false);
});

test("frontend module registers view, action, placements and settings", async () => {
  const source = fs.readFileSync(path.join(pluginDir, "main.js"), "utf8");
  const mod = await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));
  const calls = { views: [], actions: [], placements: [], settings: 0 };
  mod.activate({
    registerView(view) { calls.views.push(view); return () => {}; },
    registerAction(action) { calls.actions.push(action); return () => {}; },
    placeAction(placement) { calls.placements.push(placement); return () => {}; },
    registerSettings(mount) {
      calls.settings += 1;
      // LearnHarness 的 PluginSettingsRegistration：自定义挂载是函数本身，不是 { mount } 对象。
      assert.equal(typeof mount, "function");
      return () => {};
    },
    app: { openView() {} },
  });
  assert.equal(calls.views.length, 1);
  assert.equal(calls.views[0].id, "zhishu");
  assert.equal(calls.actions.length, 1);
  assert.equal(calls.actions[0].id, "open-zhishu");
  assert.equal(calls.placements.length, 2);
  assert.deepEqual(calls.placements.map((p) => p.location).sort(), ["graph", "sidebar"]);
  assert.equal(calls.settings, 1);
});

test("rag handlers expose warmup/status and idle search gives actionable hint", async () => {
  const http = require("node:http");
  const requests = [];
  let ragState = "idle";
  const server = http.createServer((req, res) => {
    requests.push(`${req.method} ${req.url}`);
    res.setHeader("Content-Type", "application/json; charset=utf-8");
    if (req.method === "POST" && req.url === "/api/rag_warmup") {
      ragState = "loading";
      res.end(JSON.stringify({ state: ragState, note: "", error: "" }));
      return;
    }
    if (req.method === "GET" && req.url === "/api/rag_status") {
      res.end(JSON.stringify({ state: ragState, note: "", error: "", rerank: false, cache: 2 }));
      return;
    }
    if (req.method === "POST" && req.url === "/api/rag_search") {
      res.statusCode = 503;
      res.end(JSON.stringify({ ok: false, msg: "索引未就绪", state: ragState }));
      return;
    }
    res.statusCode = 404;
    res.end(JSON.stringify({ ok: false, msg: "not found" }));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const prevUrl = process.env.AILIB_URL;
  process.env.AILIB_URL = `http://127.0.0.1:${server.address().port}`;
  try {
    const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "zhishu-plugin-rag-"));
    const { handles, tools } = loadPlugin(dataDir);
    const listTool = tools.find((tool) => tool.name === "zhishu_list_books");
    assert.ok(listTool.parameters.properties.kind.enum.includes("problem"));

    const searchTool = tools.find((tool) => tool.name === "zhishu_search_library");
    const idle = await searchTool.execute("call-idle", { query: "极限" }, new AbortController().signal);
    assert.equal(idle.details.available, false);
    assert.equal(idle.details.state, "idle");
    assert.match(idle.content[0].text, /启动全文索引/);

    const status = await handles.get("rag-status")({});
    assert.deepEqual(status, { state: "idle", note: "", error: "", rerank: false, cache: 2 });
    const warmed = await handles.get("warmup-rag")({});
    assert.equal(warmed.state, "loading");
    assert.equal(requests.filter((item) => item === "POST /api/rag_warmup").length, 1);

    const loading = await searchTool.execute("call-loading", { query: "极限" }, new AbortController().signal);
    assert.equal(loading.details.state, "loading");
    assert.match(loading.content[0].text, /正在加载/);
  } finally {
    if (prevUrl === undefined) delete process.env.AILIB_URL;
    else process.env.AILIB_URL = prevUrl;
    await new Promise((resolve) => server.close(resolve));
  }
});

test("live ai-library bridge tools work", { skip: !process.env.AILIB_TEST_URL }, async () => {
  process.env.AILIB_URL = process.env.AILIB_TEST_URL;
  delete process.env.AILIB_PASSWORD;
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "zhishu-plugin-live-"));
  const { handles, tools } = loadPlugin(dataDir);

  const state = handles.get("get-config")({});
  assert.equal(state.baseUrl, process.env.AILIB_TEST_URL);

  const status = await handles.get("test-connection")({});
  assert.equal(status.ok, true);
  assert.equal(status.health.service, "ai-library");

  const listTool = tools.find((tool) => tool.name === "zhishu_list_books");
  const listed = await listTool.execute("call-1", { kind: "all", limit: 3 }, new AbortController().signal);
  assert.match(listed.content[0].text, /知枢书库/);
  assert.ok(listed.details.items.length >= 1);
  assert.equal(listed.details.items[0].path, undefined);

  const searchTool = tools.find((tool) => tool.name === "zhishu_search_library");
  const searched = await searchTool.execute("call-2", { query: "极限", limit: 3 }, new AbortController().signal);
  assert.match(searched.content[0].text, /知枢全文检索/);
  if (searched.details.available === false) {
    assert.match(searched.content[0].text, /启动全文索引|正在加载|轻量模式/);
  } else {
    assert.equal(searched.details.ok, true);
    assert.ok(Array.isArray(searched.details.hits));
    assert.equal(searched.details.hits.length, 3);
  }
});