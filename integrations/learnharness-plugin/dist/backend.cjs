"use strict";

/**
 * 知枢书库（zhishu-library）LearnHarness 后端插件。
 *
 * 只读调用本地知枢（ai-library）的 HTTP API，不直接读写知枢数据库。
 * 配置：<plugin data>/settings.json（baseUrl）；密码：<plugin data>/credentials.json。
 * 环境变量 AILIB_URL / AILIB_PASSWORD 作为未保存配置时的兜底。
 */

const fs = require("node:fs");
const path = require("node:path");

const DEFAULT_BASE_URL = "http://127.0.0.1:5077";
const AGENTS = ["prober", "teacher", "practice"];
const MAX_PASSWORD_LENGTH = 512;

function isLoopbackHost(hostname) {
  const host = String(hostname || "").toLowerCase().replace(/^\[|\]$/g, "");
  return host === "localhost" || host === "127.0.0.1" || host === "::1";
}

function normalizeBaseUrl(raw) {
  const text = String(raw || "").trim().replace(/\/+$/, "");
  let url;
  try {
    url = new URL(text);
  } catch {
    throw new Error("知枢地址必须是完整的 http:// 或 https:// 地址，例如 http://127.0.0.1:5077");
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error("知枢地址只支持 http:// 或 https://");
  }
  if (url.username || url.password) {
    throw new Error("地址里不要包含用户名或密码，请使用下方的访问密码输入框");
  }
  if (!isLoopbackHost(url.hostname)) {
    throw new Error("为了不把访问密码发给外部主机，知枢书库只允许连接本机地址（localhost / 127.0.0.1 / ::1）");
  }
  if (url.search || url.hash) {
    throw new Error("知枢地址不要带查询参数或锚点");
  }
  const basePath = url.pathname.replace(/\/+$/, "");
  return url.origin + basePath;
}

function readJsonObject(file) {
  try {
    const text = fs.readFileSync(file, "utf8");
    const value = JSON.parse(text);
    return value && typeof value === "object" && !Array.isArray(value) ? value : {};
  } catch (error) {
    if (error && error.code === "ENOENT") return {};
    throw new Error(`插件配置文件损坏：${path.basename(file)}（${error.message}）`);
  }
}

function writeJsonAtomic(file, value) {
  const tmp = `${file}.${process.pid}.${Date.now()}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(value, null, 2) + "\n", { encoding: "utf8", mode: 0o600 });
  try {
    fs.renameSync(tmp, file);
  } catch (error) {
    try {
      fs.copyFileSync(tmp, file);
      fs.rmSync(tmp, { force: true });
    } catch {
      fs.rmSync(tmp, { force: true });
      throw error;
    }
  }
}

function createConfig(ctx) {
  const dir = ctx.dataDirectory;
  const settingsFile = path.join(dir, "settings.json");
  const credentialsFile = path.join(dir, "credentials.json");
  fs.mkdirSync(dir, { recursive: true });

  function resolve() {
    const saved = readJsonObject(settingsFile);
    const savedBase = typeof saved.baseUrl === "string" ? saved.baseUrl.trim() : "";
    const envBase = String(process.env.AILIB_URL || "").trim();
    const baseUrl = normalizeBaseUrl(savedBase || envBase || DEFAULT_BASE_URL);

    const creds = readJsonObject(credentialsFile);
    let password = "";
    let passwordSource = "none";
    if (typeof creds.password === "string" && creds.password) {
      password = creds.password;
      passwordSource = "saved";
    } else if (process.env.AILIB_PASSWORD) {
      password = String(process.env.AILIB_PASSWORD);
      passwordSource = "env";
    }
    return { baseUrl, password, passwordSource };
  }

  function publicState() {
    const cfg = resolve();
    return {
      baseUrl: cfg.baseUrl,
      passwordSet: Boolean(cfg.password),
      passwordSource: cfg.passwordSource,
      defaultBaseUrl: DEFAULT_BASE_URL,
    };
  }

  function save(input) {
    if (!input || typeof input !== "object" || Array.isArray(input)) {
      throw new Error("配置输入格式不正确");
    }
    if (input.baseUrl !== undefined) {
      const settings = readJsonObject(settingsFile);
      settings.baseUrl = normalizeBaseUrl(input.baseUrl);
      writeJsonAtomic(settingsFile, settings);
    }
    const creds = readJsonObject(credentialsFile);
    let credsChanged = false;
    if (input.clearPassword === true) {
      if (Object.prototype.hasOwnProperty.call(creds, "password")) {
        delete creds.password;
        credsChanged = true;
      }
    } else if (typeof input.password === "string" && input.password.length > 0) {
      if (input.password.length > MAX_PASSWORD_LENGTH) {
        throw new Error(`访问密码过长（最多 ${MAX_PASSWORD_LENGTH} 个字符）`);
      }
      creds.password = input.password;
      credsChanged = true;
    }
    if (credsChanged) writeJsonAtomic(credentialsFile, creds);
    return publicState();
  }

  return { resolve, publicState, save };
}

function combineSignals(first, second) {
  const list = [first, second].filter(Boolean);
  if (list.length === 0) return undefined;
  if (list.length === 1) return list[0];
  if (typeof AbortSignal !== "undefined" && typeof AbortSignal.any === "function") {
    return AbortSignal.any(list);
  }
  const controller = new AbortController();
  for (const signal of list) {
    if (signal.aborted) {
      controller.abort(signal.reason);
      break;
    }
    signal.addEventListener("abort", () => controller.abort(signal.reason), { once: true });
  }
  return controller.signal;
}

async function requestJson(cfg, pathname, options = {}) {
  const { method = "GET", query, body, timeoutMs = 20000, signal } = options;
  const url = new URL(cfg.baseUrl + pathname);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, String(value));
      }
    }
  }

  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", onAbort, { once: true });
  }

  try {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (cfg.password) {
      headers.Authorization = "Basic " + Buffer.from("ailib:" + cfg.password, "utf8").toString("base64");
    }
    let response;
    try {
      response = await fetch(url, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
        signal: controller.signal,
        redirect: "error",
      });
    } catch (error) {
      if (timedOut) {
        throw new Error(`连接知枢超时（${Math.round(timeoutMs / 1000)} 秒）：${url.origin}`);
      }
      if (signal && signal.aborted) {
        throw new Error("知枢工具调用已取消（插件停用或会话中止）");
      }
      throw new Error(
        `无法连接知枢（${url.origin}）。请先运行 ai-library 的 start-ailib.ps1，` +
        "然后在 LearnHarness 的「知枢书库」插件设置里检查地址。"
      );
    }

    const raw = await response.text();
    let data = null;
    try {
      data = raw ? JSON.parse(raw) : null;
    } catch {
      data = null;
    }
    if (response.status === 401) {
      throw new Error("知枢要求访问密码（HTTP 401），请在 LearnHarness 的「知枢书库」插件设置里填写访问密码。");
    }
    if (!response.ok) {
      const detail = data && typeof data.msg === "string" && data.msg.trim()
        ? data.msg.trim()
        : `HTTP ${response.status}`;
      const error = new Error(`知枢返回错误：${detail}`);
      error.status = response.status;
      error.payload = data;
      throw error;
    }
    if (data === null) throw new Error("知枢返回的内容不是有效 JSON");
    return data;
  } finally {
    clearTimeout(timer);
    if (signal) signal.removeEventListener("abort", onAbort);
  }
}

function toolResult(text, details = {}) {
  return { content: [{ type: "text", text }], details };
}

function asObject(input) {
  return input && typeof input === "object" && !Array.isArray(input) ? input : {};
}

function textField(value, maxLength, label) {
  if (value === undefined || value === null) return "";
  if (typeof value !== "string") throw new Error(`${label} 必须是字符串`);
  return value.trim().slice(0, maxLength);
}

function intField(value, min, max, fallback) {
  if (value === undefined || value === null) return fallback;
  const number = Number(value);
  if (!Number.isFinite(number)) return fallback;
  return Math.max(min, Math.min(max, Math.trunc(number)));
}

function pickRag(data) {
  const d = asObject(data);
  return {
    state: typeof d.state === "string" ? d.state : "unknown",
    note: String(d.note || "").slice(0, 300),
    error: String(d.error || "").slice(0, 300),
    rerank: Boolean(d.rerank),
    cache: Number.isFinite(Number(d.cache)) ? Number(d.cache) : 0,
  };
}

function safeItems(items) {
  if (!Array.isArray(items)) return [];
  return items.map((item) => ({
    id: item.id,
    type: item.type,
    title: item.title || "",
    fmt: item.fmt || "",
    tags: item.tags || "",
    source: item.source || "",
    created_at: item.created_at || "",
    excerpt: typeof item.excerpt === "string" ? item.excerpt.slice(0, 240) : "",
  }));
}

function createTools(ctx, config) {
  return [
    {
      name: "zhishu_list_books",
      label: "知枢书目检索",
      description:
        "浏览或按关键词查找本地知枢（ai-library）书架上的图书、笔记、题目与链接，返回条目 id、标题、格式、标签与摘要。" +
        "不依赖全文索引，索引未就绪时也可用。",
      parameters: {
        type: "object",
        properties: {
          query: { type: "string", description: "可选关键词，匹配书名、标签或笔记正文；留空则列出最近入库条目", maxLength: 200 },
          kind: {
            type: "string",
            enum: ["book", "note", "link", "problem", "all"],
            description: "条目类型：默认 book；查笔记用 note，查题目用 problem，查全部用 all",
          },
          limit: { type: "integer", minimum: 1, maximum: 50, description: "返回条数，默认 20" },
        },
        additionalProperties: false,
      },
      execute: async (_toolCallId, input, signal) => {
        const args = asObject(input);
        const query = textField(args.query, 200, "query");
        const kind = ["book", "note", "link", "problem", "all"].includes(args.kind) ? args.kind : "book";
        const limit = intField(args.limit, 1, 50, 20);
        const cfg = config.resolve();
        const abort = combineSignals(ctx.signal, signal);
        const data = await requestJson(cfg, "/api/learnharness/catalog", {
          query: { q: query, type: kind, limit },
          timeoutMs: 10000,
          signal: abort,
        });
        const items = safeItems(data.items);
        const totals = data.totals || {};
        const lines = [
          `知枢书库：图书 ${Number(totals.book) || 0} 本，笔记 ${Number(totals.note) || 0} 条，链接 ${Number(totals.link) || 0} 条，` +
          `题目 ${Number(totals.problem) || 0} 道。` +
          `本次筛选（${kind}${query ? `，关键词「${query}」` : ""}）命中 ${Number(data.total) || items.length} 条，返回 ${items.length} 条。`,
        ];
        for (const item of items) {
          const bits = [`[${item.type}#${item.id}] 《${item.title || "未命名"}》`];
          if (item.fmt) bits.push(`格式：${item.fmt}`);
          if (item.tags) bits.push(`标签：${item.tags}`);
          lines.push("- " + bits.join("｜"));
          if (item.excerpt) lines.push("  摘要：" + item.excerpt.replace(/\s+/g, " ").trim());
        }
        if (!items.length) {
          lines.push("没有匹配的条目。可以换关键词，或把 kind 设为 all 查看笔记与链接。");
        }
        return toolResult(lines.join("\n"), {
          ok: true, q: query, type: kind, total: data.total || 0, totals, items,
        });
      },
    },
    {
      name: "zhishu_search_library",
      label: "知枢全文检索",
      description:
        "在知枢（ai-library）的本地全文索引里做语义 + 关键词混合检索，返回书名、章节、页码与原文片段。" +
        "适合查找概念、定理、例题或某本书里的具体内容；引用时保留书名与页码。",
      parameters: {
        type: "object",
        properties: {
          query: { type: "string", minLength: 1, maxLength: 500, description: "检索问题或关键词" },
          book: { type: "string", maxLength: 300, description: "可选：只检索指定书名（与知枢索引中的书名一致）" },
          limit: { type: "integer", minimum: 1, maximum: 15, description: "返回片段数，默认 8，最多 15" },
          rerank: { type: "boolean", description: "是否启用重排，默认 true" },
        },
        required: ["query"],
        additionalProperties: false,
      },
      execute: async (_toolCallId, input, signal) => {
        const args = asObject(input);
        const query = textField(args.query, 500, "query");
        if (!query) throw new Error("query 不能为空");
        const book = textField(args.book, 300, "book");
        const limit = intField(args.limit, 1, 15, 8);
        const rerank = args.rerank !== false;
        const cfg = config.resolve();
        const abort = combineSignals(ctx.signal, signal);
        let data;
        try {
          data = await requestJson(cfg, "/api/rag_search", {
            method: "POST",
            body: { q: query, k: limit, book: book || undefined, rerank },
            timeoutMs: 120000,
            signal: abort,
          });
        } catch (error) {
          if (error && error.status === 503 && error.payload) {
            const state = error.payload.state || "unknown";
            const message = error.payload.msg || "索引未就绪";
            const hint = state === "loading"
              ? "知枢全文索引正在加载（首次可能需要 1–3 分钟），请稍等片刻后再重试；在等待期间可先用 zhishu_list_books 浏览书目。"
              : state === "disabled"
                ? "知枢当前处于轻量模式，未启用全文索引；请改用 zhishu_list_books 与 zhishu_read_item。"
                : "请在 LearnHarness 的「知枢书库」页面点击「启动全文索引」按钮（或打开知枢的 /rag 页面）加载索引，完成后再试；在此之前可先用 zhishu_list_books 浏览书目、zhishu_get_page_text 读 PDF 页文本。";
            return toolResult(
              `知枢全文检索暂不可用（state=${state}）：${message}。${hint}`,
              { ok: false, available: false, state, message, hint }
            );
          }
          throw error;
        }
        const hits = Array.isArray(data.hits) ? data.hits : [];
        const lines = [
          `知枢全文检索「${query}」${book ? `（限《${book}》）` : ""}：命中 ${hits.length} 条` +
          `${Number.isFinite(Number(data.ms)) ? `，耗时 ${data.ms}ms` : ""}。`,
        ];
        hits.forEach((hit, index) => {
          const header = [`[${index + 1}] 《${hit.book || "未知书名"}》`];
          if (hit.chapter) header.push(`章节：${hit.chapter}`);
          if (hit.page_start) {
            header.push(hit.page_end && hit.page_end !== hit.page_start
              ? `第 ${hit.page_start}-${hit.page_end} 页`
              : `第 ${hit.page_start} 页`);
          }
          if (hit.cat) header.push(`分类：${hit.cat}`);
          lines.push(header.join("｜"));
          const snippet = String(hit.text || "").replace(/\s+/g, " ").trim().slice(0, 600);
          lines.push(snippet || "（片段为空）");
        });
        if (!hits.length) {
          lines.push("没有检索到相关片段。可以换更具体的关键词，或去掉 book 限制再试。");
        }
        const compactHits = hits.map((hit) => ({
          book: hit.book || "",
          chapter: hit.chapter || "",
          page_start: hit.page_start || 0,
          page_end: hit.page_end || 0,
          cat: hit.cat || "",
          text: String(hit.text || "").slice(0, 600),
        }));
        return toolResult(lines.join("\n"), {
          ok: true, q: query, book: book || "", ms: data.ms || 0, hits: compactHits,
        });
      },
    },
    {
      name: "zhishu_get_page_text",
      label: "知枢 PDF 页文本",
      description: "读取知枢书架中某本 PDF 的指定页文本（页码从 1 开始，与全文检索返回的页码对齐）。",
      parameters: {
        type: "object",
        properties: {
          book: { type: "string", minLength: 1, maxLength: 300, description: "书名（与知枢索引/书目中的书名一致）" },
          page: { type: "integer", minimum: 1, description: "页码，从 1 开始" },
        },
        required: ["book", "page"],
        additionalProperties: false,
      },
      execute: async (_toolCallId, input, signal) => {
        const args = asObject(input);
        const book = textField(args.book, 300, "book");
        const page = intField(args.page, 1, 100000, 0);
        if (!book) throw new Error("book 不能为空");
        if (!page) throw new Error("page 必须是从 1 开始的整数");
        const cfg = config.resolve();
        const abort = combineSignals(ctx.signal, signal);
        const data = await requestJson(cfg, "/api/book_page_text", {
          query: { book, page },
          timeoutMs: 30000,
          signal: abort,
        });
        const mappedNote = data.mapped ? "（页码已按同名版本对齐）" : "";
        const text = String(data.text || "").trim();
        const header = `《${book}》第 ${data.page || page}/${data.pages || "?"} 页${mappedNote}：`;
        const body = text || "（本页没有可提取的文本，可能是扫描图片页；可改用 zhishu_search_library 检索 OCR 片段）";
        return toolResult(`${header}\n${body}`, {
          ok: true, book, page: data.page || page, pages: data.pages || 0,
          chars: data.chars || text.length, mapped: data.mapped || null,
        });
      },
    },
    {
      name: "zhishu_read_item",
      label: "知枢条目正文",
      description:
        "按条目 id 读取知枢里的笔记、链接、题目或 TXT/Markdown 书籍正文。" +
        "PDF 请先用 zhishu_get_page_text 按页读取；EPUB 请先用 zhishu_search_library 检索片段。",
      parameters: {
        type: "object",
        properties: {
          id: { type: "integer", minimum: 1, description: "知枢条目 id（来自 zhishu_list_books 返回的 [类型#id]）" },
          max_chars: { type: "integer", minimum: 500, maximum: 12000, description: "最多返回的字符数，默认 6000" },
        },
        required: ["id"],
        additionalProperties: false,
      },
      execute: async (_toolCallId, input, signal) => {
        const args = asObject(input);
        const id = intField(args.id, 1, 2147483647, 0);
        if (!id) throw new Error("id 必须是正整数");
        const maxChars = intField(args.max_chars, 500, 12000, 6000);
        const cfg = config.resolve();
        const abort = combineSignals(ctx.signal, signal);
        let data;
        try {
          data = await requestJson(cfg, `/api/learnharness/item/${id}`, {
            query: { max_chars: maxChars },
            timeoutMs: 30000,
            signal: abort,
          });
        } catch (error) {
          if (error && (error.status === 415 || error.status === 404)) {
            return toolResult(`无法直接读取条目 #${id}：${error.message}`, {
              ok: false, id, status: error.status,
            });
          }
          throw error;
        }
        let text = String(data.text || "");
        if (text.length > maxChars) text = text.slice(0, maxChars) + "\n……（已截断）";
        const meta = [
          `[${data.type || "条目"}#${data.id || id}] 《${data.title || "未命名"}》`,
          data.fmt ? `格式：${data.fmt}` : "",
          data.tags ? `标签：${data.tags}` : "",
        ].filter(Boolean).join("｜");
        const tail = data.truncated ? "\n（原文较长，已按 max_chars 截断；可增大 max_chars 继续读取开头部分）" : "";
        return toolResult(`${meta}\n\n${text || "（正文为空）"}${tail}`, {
          ok: true, id: data.id || id, type: data.type || "", title: data.title || "",
          fmt: data.fmt || "", tags: data.tags || "", chars: data.chars || text.length,
          truncated: Boolean(data.truncated) || text.length > maxChars,
        });
      },
    },
  ];
}

const INSTRUCTIONS = [
  "本地「知枢」书库（用户自己的 ai-library 个人图书馆）已通过只读插件接入。",
  "可用工具：",
  "- zhishu_list_books：浏览/按关键词查找书架上的书、笔记、题目与链接（不依赖全文索引）；",
  "- zhishu_search_library：在知枢全文索引中做语义+关键词混合检索，返回书名、章节、页码与原文片段；",
  "- zhishu_get_page_text：读取某本 PDF 指定页的文本；",
  "- zhishu_read_item：按条目 id 读取笔记、链接、题目或文本类书籍正文。",
  "当学习者要求基于「我的书库 / 知枢 / 书架 / 某本书」讲解、出题、举例或核对原文时，先用这些工具检索，再组织回答或命题。",
  "引用书库内容时注明书名，并尽量带上章节或页码；不要编造未检索到的原文。",
  "这些工具是只读的：不要声称已经修改、上传或删除知枢书架内容。",
  "若工具提示知枢未启动、要求密码或全文索引未就绪，请如实告诉学习者，并给出对应处理方式：启动 ai-library、在插件设置填写密码、或在「知枢书库」插件页点击「启动全文索引」（也可让学习者稍后重试检索）。",
].join("\n");

exports.activate = (ctx) => {
  const config = createConfig(ctx);

  ctx.handle("get-config", () => config.publicState());
  ctx.handle("save-config", (input) => config.save(input));
  ctx.handle("rag-status", async () => {
    const cfg = config.resolve();
    const status = await requestJson(cfg, "/api/rag_status", { timeoutMs: 5000, signal: ctx.signal });
    return pickRag(status);
  });
  ctx.handle("warmup-rag", async () => {
    const cfg = config.resolve();
    await requestJson(cfg, "/api/rag_warmup", { method: "POST", body: {}, timeoutMs: 8000, signal: ctx.signal });
    try {
      const status = await requestJson(cfg, "/api/rag_status", { timeoutMs: 5000, signal: ctx.signal });
      return pickRag(status);
    } catch {
      return { state: "loading", note: "", error: "", rerank: false, cache: 0 };
    }
  });
  ctx.handle("test-connection", async (input) => {
    const args = asObject(input);
    let cfg = config.resolve();
    if (typeof args.baseUrl === "string" && args.baseUrl.trim()) {
      cfg = { ...cfg, baseUrl: normalizeBaseUrl(args.baseUrl) };
    }
    const health = await requestJson(cfg, "/api/health", { timeoutMs: 5000, signal: ctx.signal });
    let details = null;
    try {
      details = await requestJson(cfg, "/api/learnharness/status", { timeoutMs: 7000, signal: ctx.signal });
    } catch {
      details = null;
    }
    return {
      ok: true,
      baseUrl: cfg.baseUrl,
      health,
      learnharness: details
        ? {
            running: Boolean(details.running),
            url: details.url || "",
            library: details.library || {},
            rag: details.rag ? pickRag(details.rag) : {},
            plugin: details.plugin || {},
          }
        : null,
    };
  });

  ctx.registerInstructions({ agents: AGENTS, text: INSTRUCTIONS });
  ctx.registerTools({
    agents: AGENTS,
    create: () => createTools(ctx, config),
  });
};