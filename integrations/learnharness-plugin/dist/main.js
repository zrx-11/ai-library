const TOOL_HELP = [
  ["zhishu_list_books", "按关键词浏览知枢书架上的书、笔记、题目与链接（不依赖全文索引）"],
  ["zhishu_search_library", "在知枢全文索引中混合检索，返回书名、章节、页码与片段"],
  ["zhishu_get_page_text", "读取某本 PDF 指定页的文本"],
  ["zhishu_read_item", "按 id 读取笔记、题目、链接或文本类书籍正文"],
];

const ACTIVE_AGENTS = ["出题 Prober", "教师 Teacher", "练习 Practice"];

function make(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function isLoopbackUrl(raw) {
  try {
    const url = new URL(raw);
    const host = url.hostname.replace(/^\[|\]$/g, "").toLowerCase();
    return (url.protocol === "http:" || url.protocol === "https:") &&
      (host === "localhost" || host === "127.0.0.1" || host === "::1");
  } catch {
    return false;
  }
}

function describeRagState(rag) {
  const r = rag || {};
  const state = r.state || "unknown";
  if (state === "ready") return "已就绪，可直接检索" + (r.note ? `（${r.note}）` : "");
  if (state === "loading") return "加载中（首次可能需要 1–3 分钟）";
  if (state === "idle") return "未加载（点击下方「启动全文索引」）";
  if (state === "error") return "加载失败" + (r.error ? `：${r.error}` : "");
  if (state === "disabled") return "已关闭（知枢轻量模式）";
  if (state === "unknown") return "未知";
  return state;
}

function describeConnection(result) {
  const health = result.health || {};
  const lh = result.learnharness || {};
  const library = lh.library || {};
  const rag = lh.rag || {};
  const lines = [];
  lines.push(`已连接知枢：${result.baseUrl || ""}（服务 ${health.service || "ai-library"}）`);
  if (lh && lh.library) {
    lines.push(
      `书库：图书 ${library.books || 0} 本，笔记 ${library.notes || 0} 条，链接 ${library.links || 0} 条，题目 ${library.problems || 0} 道`
    );
    lines.push(`全文索引：${describeRagState(rag)}`);
    lines.push(`LearnHarness：${lh.running ? "运行中" : "未运行"}${lh.url ? "（" + lh.url + "）" : ""}`);
  }
  return lines.join("\n");
}

function mountView(ctx, container, signal) {
  let alive = !signal.aborted;
  const onAbort = () => { alive = false; };
  signal.addEventListener("abort", onAbort, { once: true });

  container.classList.add("zhishu-lh-root", "zhishu-lh-view");
  const header = make("div", null, "zhishu-lh-header");
  const heading = make("h2", "知枢书库", "zhishu-lh-title");
  const badge = make("span", "检测中…", "zhishu-lh-badge");
  header.append(heading, badge);
  const intro = make(
    "p",
    "这个插件把本地知枢（ai-library）的只读接口接入 LearnHarness。启用后，教师、出题与练习 Agent 可按需检索你的书架与笔记。",
    "zhishu-lh-muted"
  );

  const statusBox = make("pre", "正在检测知枢连接…", "zhishu-lh-status");
  statusBox.setAttribute("role", "status");

  const actions = make("div", null, "zhishu-lh-actions");
  const testBtn = make("button", "重新检测", "zhishu-lh-btn");
  testBtn.type = "button";
  const warmBtn = make("button", "启动全文索引", "zhishu-lh-btn");
  warmBtn.type = "button";
  warmBtn.hidden = true;
  const openBtn = make("button", "打开知枢书架", "zhishu-lh-btn zhishu-lh-btn-secondary");
  openBtn.type = "button";
  const settingsBtn = make("button", "插件设置", "zhishu-lh-btn zhishu-lh-btn-secondary");
  settingsBtn.type = "button";
  actions.append(testBtn, warmBtn, openBtn, settingsBtn);

  const errorBox = make("p", "", "zhishu-lh-error");
  errorBox.setAttribute("role", "alert");

  const sectionTitle = make("h3", "提供给 LearnHarness 的工具", "zhishu-lh-section-title");
  const toolList = make("ul", null, "zhishu-lh-list");
  for (const [name, description] of TOOL_HELP) {
    const item = make("li");
    item.append(make("code", name, "zhishu-lh-code"), make("span", " " + description));
    toolList.append(item);
  }
  const agentsLine = make(
    "p",
    "注入范围：" + ACTIVE_AGENTS.join(" / ") + "（只读工具；不会修改知枢书架或学习记录）。",
    "zhishu-lh-muted"
  );

  container.append(header, intro, statusBox, actions, errorBox, sectionTitle, toolList, agentsLine);

  let baseUrl = "http://127.0.0.1:5077";
  let lastResult = null;
  let currentRag = null;
  let pollTimer = null;
  let pollDeadline = 0;

  const clearPoll = () => {
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
  };

  const renderStatus = () => {
    if (!lastResult) return;
    const lh = lastResult.learnharness || {};
    statusBox.textContent = describeConnection({
      ...lastResult,
      learnharness: { ...lh, rag: currentRag || lh.rag || {} },
    });
  };

  const applyRagState = (rag, { allowPoll = true } = {}) => {
    currentRag = rag || {};
    const state = currentRag.state || "unknown";
    if (state === "loading") {
      warmBtn.hidden = false;
      warmBtn.disabled = true;
      warmBtn.textContent = "索引加载中…";
      if (allowPoll && alive) schedulePoll();
    } else if (state === "idle" || state === "error") {
      warmBtn.hidden = false;
      warmBtn.disabled = false;
      warmBtn.textContent = state === "error" ? "重试加载全文索引" : "启动全文索引";
    } else {
      warmBtn.hidden = true;
      warmBtn.disabled = false;
      warmBtn.textContent = "启动全文索引";
      clearPoll();
      pollDeadline = 0;
    }
    renderStatus();
  };

  function schedulePoll() {
    if (!alive || pollTimer) return;
    if (!pollDeadline) pollDeadline = Date.now() + 5 * 60 * 1000;
    if (Date.now() > pollDeadline) return;
    pollTimer = setTimeout(async () => {
      pollTimer = null;
      if (!alive) return;
      try {
        const rag = await ctx.call("rag-status", {});
        if (alive) applyRagState(rag);
      } catch {
        // 轮询失败时保持当前显示，不打断已建立的连接。
      }
    }, 2000);
  }

  const runTest = async () => {
    if (!alive) return;
    errorBox.textContent = "";
    badge.textContent = "检测中…";
    badge.className = "zhishu-lh-badge";
    testBtn.disabled = true;
    try {
      const result = await ctx.call("test-connection", {});
      if (!alive) return;
      baseUrl = result.baseUrl || baseUrl;
      lastResult = result;
      badge.textContent = "已连接";
      badge.className = "zhishu-lh-badge zhishu-lh-badge-ok";
      clearPoll();
      pollDeadline = 0;
      applyRagState(result.learnharness && result.learnharness.rag);
    } catch (error) {
      if (!alive) return;
      lastResult = null;
      clearPoll();
      statusBox.textContent = "未能连接知枢。";
      badge.textContent = "未连接";
      badge.className = "zhishu-lh-badge zhishu-lh-badge-off";
      warmBtn.hidden = true;
      errorBox.textContent = error instanceof Error ? error.message : String(error);
    } finally {
      if (alive) testBtn.disabled = false;
    }
  };

  testBtn.addEventListener("click", () => { void runTest(); });
  warmBtn.addEventListener("click", async () => {
    if (!alive) return;
    errorBox.textContent = "";
    warmBtn.disabled = true;
    warmBtn.textContent = "正在启动…";
    try {
      const rag = await ctx.call("warmup-rag", {});
      if (!alive) return;
      pollDeadline = Date.now() + 5 * 60 * 1000;
      applyRagState(rag);
    } catch (error) {
      if (!alive) return;
      errorBox.textContent = error instanceof Error ? error.message : String(error);
      applyRagState({ ...(currentRag || {}), state: currentRag && currentRag.state ? currentRag.state : "idle" }, { allowPoll: false });
      if (currentRag && currentRag.state !== "loading") {
        warmBtn.disabled = false;
        warmBtn.textContent = "启动全文索引";
      }
    }
  });
  openBtn.addEventListener("click", () => {
    if (isLoopbackUrl(baseUrl)) window.open(baseUrl, "_blank", "noopener");
  });
  settingsBtn.addEventListener("click", () => ctx.app.openSettings());

  void (async () => {
    try {
      const state = await ctx.call("get-config", {});
      if (!alive || !state) return;
      if (state.baseUrl && isLoopbackUrl(state.baseUrl)) baseUrl = state.baseUrl;
    } catch {
      // 配置读取失败时仍尝试使用默认地址检测。
    }
    if (alive) await runTest();
  })();

  return () => {
    alive = false;
    clearPoll();
    signal.removeEventListener("abort", onAbort);
    container.replaceChildren();
    container.classList.remove("zhishu-lh-root", "zhishu-lh-view");
  };
}

function mountSettings(ctx, container, signal) {
  let alive = !signal.aborted;
  const onAbort = () => { alive = false; };
  signal.addEventListener("abort", onAbort, { once: true });

  container.classList.add("zhishu-lh-root", "zhishu-lh-settings");
  const heading = make("h3", "知枢书库连接", "zhishu-lh-section-title");
  const intro = make(
    "p",
    "插件通过本机 HTTP 接口读取知枢（ai-library）书架。默认地址 http://127.0.0.1:5077；只允许连接本机回环地址。密码只保存在 LearnHarness 插件数据目录的 credentials.json 中，不会回显。",
    "zhishu-lh-muted"
  );

  const baseLabel = make("label", "知枢地址", "zhishu-lh-label");
  const baseInput = make("input", null, "zhishu-lh-input");
  baseInput.type = "url";
  baseInput.placeholder = "http://127.0.0.1:5077";
  baseInput.spellcheck = false;
  baseInput.autocomplete = "off";
  baseLabel.append(baseInput);

  const passLabel = make("label", "访问密码（可选）", "zhishu-lh-label");
  const passInput = make("input", null, "zhishu-lh-input");
  passInput.type = "password";
  passInput.placeholder = "未设置（知枢本地默认无密码，可留空）";
  passInput.autocomplete = "new-password";
  passLabel.append(passInput);

  const note = make(
    "p",
    "若知枢启动时设置了 AILIB_PASSWORD，请在这里填写同一个密码；也可以不改这里，改为在启动 LearnHarness 前设置 AILIB_PASSWORD 环境变量。留空保存不会清除已保存密码。",
    "zhishu-lh-muted"
  );

  const actions = make("div", null, "zhishu-lh-actions");
  const saveBtn = make("button", "保存", "zhishu-lh-btn");
  saveBtn.type = "button";
  const testBtn = make("button", "测试连接", "zhishu-lh-btn zhishu-lh-btn-secondary");
  testBtn.type = "button";
  const clearBtn = make("button", "清除已保存密码", "zhishu-lh-btn zhishu-lh-btn-secondary");
  clearBtn.type = "button";
  actions.append(saveBtn, testBtn, clearBtn);

  const message = make("p", "", "zhishu-lh-status");
  message.setAttribute("role", "status");
  const errorBox = make("p", "", "zhishu-lh-error");
  errorBox.setAttribute("role", "alert");

  container.append(heading, intro, baseLabel, passLabel, note, actions, message, errorBox);

  const setError = (text) => { errorBox.textContent = text || ""; };
  const setMessage = (text) => { message.textContent = text || ""; };

  const applyState = (state) => {
    if (!alive || !state) return;
    baseInput.value = state.baseUrl || "";
    passInput.value = "";
    if (state.passwordSet) {
      passInput.placeholder = state.passwordSource === "env"
        ? "已从环境变量 AILIB_PASSWORD 读取（留空保持不变）"
        : "已保存（留空保持不变）";
    } else {
      passInput.placeholder = "未设置（知枢本地默认无密码，可留空）";
    }
  };

  const loadState = async () => {
    try {
      const state = await ctx.call("get-config", {});
      applyState(state);
    } catch (error) {
      if (alive) setError(error instanceof Error ? error.message : String(error));
    }
  };

  saveBtn.addEventListener("click", async () => {
    if (!alive) return;
    setError("");
    setMessage("正在保存…");
    saveBtn.disabled = true;
    try {
      const payload = { baseUrl: baseInput.value.trim() };
      if (passInput.value) payload.password = passInput.value;
      const state = await ctx.call("save-config", payload);
      if (!alive) return;
      applyState(state);
      setMessage("已保存。");
    } catch (error) {
      if (!alive) return;
      setMessage("");
      setError(error instanceof Error ? error.message : String(error));
    } finally {
      if (alive) saveBtn.disabled = false;
    }
  });

  clearBtn.addEventListener("click", async () => {
    if (!alive) return;
    setError("");
    setMessage("正在清除…");
    clearBtn.disabled = true;
    try {
      const state = await ctx.call("save-config", { clearPassword: true });
      if (!alive) return;
      applyState(state);
      setMessage("已清除保存的密码。");
    } catch (error) {
      if (!alive) return;
      setMessage("");
      setError(error instanceof Error ? error.message : String(error));
    } finally {
      if (alive) clearBtn.disabled = false;
    }
  });

  testBtn.addEventListener("click", async () => {
    if (!alive) return;
    setError("");
    setMessage("正在测试连接…");
    testBtn.disabled = true;
    try {
      const input = {};
      const candidate = baseInput.value.trim();
      if (candidate) input.baseUrl = candidate;
      const result = await ctx.call("test-connection", input);
      if (!alive) return;
      setMessage(describeConnection(result));
    } catch (error) {
      if (!alive) return;
      setMessage("");
      setError(error instanceof Error ? error.message : String(error));
    } finally {
      if (alive) testBtn.disabled = false;
    }
  });

  void loadState();

  return () => {
    alive = false;
    signal.removeEventListener("abort", onAbort);
    container.replaceChildren();
    container.classList.remove("zhishu-lh-root", "zhishu-lh-settings");
  };
}

export function activate(ctx) {
  ctx.registerView({
    id: "zhishu",
    name: "知枢书库",
    mount(container, signal) {
      return mountView(ctx, container, signal);
    },
  });
  ctx.registerAction({
    id: "open-zhishu",
    name: "打开知枢书库桥接",
    run: () => ctx.app.openView("zhishu"),
  });
  ctx.placeAction({ id: "zhishu-sidebar", actionId: "open-zhishu", location: "sidebar" });
  ctx.placeAction({ id: "zhishu-graph", actionId: "open-zhishu", location: "graph" });

  ctx.registerSettings((container, signal) => mountSettings(ctx, container, signal));
}