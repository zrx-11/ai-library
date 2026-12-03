const {
  Plugin, ItemView, Notice, Modal, MarkdownView, MarkdownRenderer,
  PluginSettingTab, Setting,
} = require('obsidian');

const VIEW_TYPE = "ai-library-view";
const DEFAULT_BASE = "http://127.0.0.1:5077";

/* 检索块开头会带一层「[书] 书名 > 版本号 / 页码」的上下文头，展示和引用都清掉 */
function cleanText(s) {
  return String(s || "")
    .replace(/^\[[^\]]+\][^\n]*\n/, "")
    .replace(/^\d+\s*\n/, "")
    .trim();
}

/* ---------------- 面板 ---------------- */

class AilibView extends ItemView {
  constructor(leaf, plugin) {
    super(leaf);
    this.plugin = plugin;
    this.hits = [];
    this.answering = false;
  }

  getViewType() { return VIEW_TYPE; }
  getDisplayText() { return "AI 书库"; }
  getIcon() { return "library"; }

  async onOpen() {
    const root = this.contentEl;
    root.empty();
    root.addClass("ailib-view");

    const bar = root.createDiv({ cls: "ailib-bar" });
    this.input = bar.createEl("input", { type: "text", placeholder: "搜书库，回车" });
    this.input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.isComposing) this.doSearch();
    });
    const btn = bar.createEl("button", { text: "搜索" });
    btn.addEventListener("click", () => this.doSearch());

    this.statusEl = root.createDiv({ cls: "ailib-status" });
    this.listEl = root.createDiv({ cls: "ailib-list" });

    const ask = root.createDiv({ cls: "ailib-askbar" });
    this.askInput = ask.createEl("input", { type: "text", placeholder: "就这一问找 DeepTutor" });
    this.askInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.isComposing) this.doAsk(this.askInput.value);
    });
    const follow = ask.createEl("label", { cls: "ailib-follow" });
    this.followBox = follow.createEl("input", { type: "checkbox" });
    follow.createSpan({ text: "接着上轮" });
    const askBtn = ask.createEl("button", { text: "提问" });
    askBtn.addEventListener("click", () => this.doAsk(this.askInput.value));

    this.answerEl = root.createDiv({ cls: "ailib-answer" });
  }

  async onClose() {}

  status(text) { this.statusEl.setText(text || ""); }

  async doSearch() {
    const q = (this.input.value || "").trim();
    if (!q) return;
    this.status("检索中…");
    this.listEl.empty();
    this.hits = [];
    try {
      const r = await fetch(this.plugin.settings.baseUrl.replace(/\/$/, "") + "/api/rag_search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ q, k: Number(this.plugin.settings.topK) || 10 }),
      });
      const d = await r.json();
      if (!d.ok) throw new Error(d.msg || "检索失败");
      this.hits = d.hits || [];
      this.renderHits();
      this.status(`${this.hits.length} 条 · ${d.ms} ms`);
    } catch (e) {
      this.status("检索失败：" + (e && e.message ? e.message : e));
    }
  }

  renderHits() {
    this.listEl.empty();
    for (const hit of this.hits) {
      const card = this.listEl.createDiv({ cls: "ailib-card" });
      const meta = [hit.book, hit.chapter, hit.page_start ? `p.${hit.page_start}` : ""]
        .filter(Boolean).join(" · ");
      card.createDiv({ cls: "ailib-meta", text: meta });
      card.createDiv({ cls: "ailib-text", text: cleanText(hit.text).slice(0, 320) });

      const acts = card.createDiv({ cls: "ailib-acts" });
      const ins = acts.createEl("button", { text: "插入笔记" });
      ins.addEventListener("click", () => this.insertQuote(hit));
      const askBtn = acts.createEl("button", { text: "问这条" });
      askBtn.addEventListener("click", () => {
        const q = `请就下面这段原文解释一遍，300 字以内：\n${cleanText(hit.text).slice(0, 160)}`;
        this.askInput.value = q;
        this.doAsk(q, hit);
      });
      if (hit.page_start && hit.type !== "paper") {
        const pg = acts.createEl("button", { text: "看原页 p." + hit.page_start });
        pg.addEventListener("click", () => new PageModal(this.app, this.plugin, hit).open());
      }
    }
  }

  quoteMarkdown(hit) {
    const body = cleanText(hit.text).split("\n").slice(0, 4).join("\n> ");
    const src = [hit.book, hit.chapter, hit.page_start ? `p.${hit.page_start}` : ""]
      .filter(Boolean).join("，");
    return `> ${body}\n>\n> —— ${src}\n\n`;
  }

  insertQuote(hit) {
    const active = this.app.workspace.getActiveViewOfType(MarkdownView);
    const view = active || this.plugin.lastMd;
    if (!view || !view.editor) {
      new Notice("先打开一篇笔记，再插入");
      return;
    }
    const ed = view.editor;
    const text = this.quoteMarkdown(hit);
    const focused = ed.hasFocus ? ed.hasFocus() : false;
    if (focused) {
      // 编辑器在前台：插到光标处
      ed.replaceRange(text, ed.getCursor());
    } else {
      // 从侧栏插入：编辑器没焦点，getCursor 会停在 0，改成追加到文末
      ed.replaceRange(text, { line: ed.lineCount(), ch: 0 });
    }
    new Notice("已插入到《" + (view.file ? view.file.basename : "当前笔记") + "》");
  }

  async doAsk(question, hit) {
    let q = (question || "").trim();
    if (!q) return;
    // 从某条命中发起的提问，把原文带进问题里，否则模型只能靠自己去检索
    if (hit && hit.text && q.length < 40) {
      q += "\n\n原文片段：\n" + cleanText(hit.text).slice(0, 200);
    }
    if (this.answering) {
      new Notice("上一问还在跑");
      return;
    }
    this.answering = true;
    this.status("提问中…");
    this.answerEl.empty();
    const pre = this.answerEl.createEl("pre");
    pre.setText("");

    let text = "";
    const sources = [];
    let sid = "";
    const follow = !!(this.followBox && this.followBox.checked);

    try {
      const resp = await fetch(this.plugin.settings.baseUrl.replace(/\/$/, "") + "/api/ask_stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          q,
          kb: "ai-library-全库",
          book: hit && hit.book ? hit.book : "",
          session: follow ? (this.plugin.lastSession || null) : null,
        }),
      });
      if (!resp.ok) throw new Error("HTTP " + resp.status);

      const reader = resp.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const parts = buf.split("\n\n");
        buf = parts.pop();
        for (const part of parts) {
          if (!part.startsWith("data: ")) continue;
          let evt;
          try { evt = JSON.parse(part.slice(6)); } catch { continue; }
          if (evt.t === "d") {
            text += evt.v || "";
            pre.setText(text);
          } else if (evt.t === "sid") {
            sid = evt.v || sid;
          } else if (evt.t === "src") {
            (evt.v || []).forEach((s) => sources.push(s));
          } else if (evt.t === "err") {
            throw new Error(evt.v);
          } else if (evt.t === "end") {
            const v = evt.v || {};
            text = v.answer || text;
            if (v.session) sid = v.session;
          }
        }
      }

      this.plugin.lastSession = sid || "";
      this.plugin.lastQuestion = q;
      await this.renderAnswer(text, sources);
      this.status(sources.length ? `${sources.length} 条引用` : "");
    } catch (e) {
      pre.setText("出错：" + (e && e.message ? e.message : e));
      this.status("失败");
    } finally {
      this.answering = false;
    }
  }

  async renderAnswer(md, sources) {
    this.answerEl.empty();
    const box = this.answerEl.createDiv();
    await renderMarkdown(this.app, normalizeMath(md || "(空)"), box, this);
    if (sources && sources.length) {
      const s = this.answerEl.createDiv({ cls: "ailib-src" });
      s.setText("引用：" + sources.map((x) => {
        const bits = [x.book, x.chapter, x.page ? `p.${x.page}` : ""].filter(Boolean);
        return bits.join(" ");
      }).join("；"));
    }
  }
}

function normalizeMath(md) {
  // DeepTutor 用 \(...\) / \[...\] 写公式，Obsidian 的 MathJax 只认 $ / $$
  return String(md || "")
    .replace(/\\\[([\s\S]*?)\\\]/g, (m, p1) => "$$" + p1 + "$$")
    .replace(/\\\(([\s\S]*?)\\\)/g, (m, p1) => "$" + p1 + "$");
}

async function renderMarkdown(app, md, el, component) {
  try {
    if (MarkdownRenderer.render) {
      await MarkdownRenderer.render(app, md, el, "", component);
    } else {
      await MarkdownRenderer.renderMarkdown(md, el, "", component);
    }
  } catch (e) {
    el.createEl("pre").setText(md);
  }
}

/* ---------------- 设置 ---------------- */

class PageModal extends Modal {
  constructor(app, plugin, hit) {
    super(app);
    this.plugin = plugin;
    this.hit = hit;
    this.page = Number(hit.page_start) || 1;
    this.pages = 0;
    this.req = 0;
    // 命中块的原文，交给后端在页面上高亮
    this.hl = String(hit.text || "");
    this.dpi = 110;
    this.focus = false;
    this.obj = "";
  }

  onOpen() {
    const { contentEl, titleEl } = this;
    titleEl.setText(this.hit.book || "原书");
    contentEl.addClass("ailib-pg");
    // Obsidian 的模态框默认 560px 宽，装不下一整页书影，单独放宽
    this.modalEl.addClass("ailib-pg-wide");

    const bar = contentEl.createDiv({ cls: "ailib-pgbar" });
    this.focusBtn = bar.createEl("button", { text: "只看这段" });
    this.focusBtn.style.display = this.hl ? "" : "none";
    this.focusBtn.addEventListener("click", () => {
      if (!this.hl) return;
      this.focus = !this.focus;
      this.load();
    });
    this.zoomBtn = bar.createEl("button", { text: "放大" });
    this.zoomBtn.addEventListener("click", () => {
      this.dpi = this.dpi >= 200 ? 110 : (this.dpi >= 150 ? 200 : 150);
      this.load();
    });
    const askBtn = bar.createEl("button", { text: "就这页问" });
    askBtn.addEventListener("click", () => this.askPage());
    const copyBtn = bar.createEl("button", { text: "复制文字" });
    copyBtn.addEventListener("click", async () => {
      try {
        const d = await this.pageText();
        if (!d.text) { new Notice("这一页没有可提取的文字"); return; }
        await navigator.clipboard.writeText(d.text);
        copyBtn.setText("已复制");
        setTimeout(() => copyBtn.setText("复制文字"), 1600);
      } catch (e) {
        new Notice("取不到文字：" + e.message);
      }
    });
    const prev = bar.createEl("button", { text: "上一页" });
    prev.addEventListener("click", () => this.step(-1));
    const next = bar.createEl("button", { text: "下一页" });
    next.addEventListener("click", () => this.step(1));
    this.numEl = bar.createEl("span", { cls: "ailib-pgnum" });

    this.bodyEl = contentEl.createDiv({ cls: "ailib-pgbody" });
    this.load();
  }

  numText() {
    this.numEl.setText("p." + this.page + (this.pages ? " / " + this.pages : ""));
  }

  async load() {
    const req = ++this.req;
    this.numText();
    this.focusBtn.setText(this.focus ? "看整页" : "只看这段");
    this.zoomBtn.setText(this.dpi >= 200 ? "缩小" : (this.dpi >= 150 ? "原始" : "放大"));
    this.bodyEl.empty();
    this.bodyEl.createDiv({ cls: "ailib-pgmiss", text: "正在渲染这一页…" });

    const base = this.plugin.settings.baseUrl.replace(/\/$/, "");
    if (!this.pages) {
      try {
        const r = await fetch(base + "/api/book_resolve?book=" + encodeURIComponent(this.hit.book || ""));
        const d = await r.json();
        if (req === this.req && d.ok && d.pages) {
          this.pages = d.pages;
          this.numText();
        }
      } catch (e) { /* 拿不到总页数就只显示当前页 */ }
    }

    let url = base + "/api/book_page?book=" + encodeURIComponent(this.hit.book || "") +
      "&page=" + this.page + "&zoom=" + this.dpi;
    if (this.hl) url += "&hl=" + encodeURIComponent(this.hl);
    if (this.focus) url += "&focus=1";

    if (this.obj) { URL.revokeObjectURL(this.obj); this.obj = ""; }

    fetch(url).then((r) => {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.blob();
    }).then((blob) => {
      if (req !== this.req) return;
      const obj = URL.createObjectURL(blob);
      const img = new Image();
      img.onload = () => {
        if (req !== this.req) { URL.revokeObjectURL(obj); return; }
        this.bodyEl.empty();
        this.bodyEl.appendChild(img);
        this.obj = obj;
      };
      img.src = obj;
    }).catch(() => {
      if (req !== this.req) return;
      this.bodyEl.empty();
      this.bodyEl.createDiv({
        cls: "ailib-pgmiss",
        text: "这一页翻不出来。多半是书库里没有同名文件，或者它不是 PDF。",
      });
    });
  }

  async pageText() {
    const base = this.plugin.settings.baseUrl.replace(/\/$/, "");
    const r = await fetch(base + "/api/book_page_text?book=" + encodeURIComponent(this.hit.book || "") + "&page=" + this.page);
    const d = await r.json().catch(() => ({ ok: false, msg: "返回不是 JSON" }));
    if (!d.ok) throw new Error(d.msg || "取不到文字");
    return d;
  }

  /* 翻页是只读终点，取到这一页的文字才能接着问 */
  async askPage() {
    const book = this.hit.book || "";
    const page = this.page;
    let d;
    try { d = await this.pageText(); } catch (e) {
      new Notice("这页取不到文字：" + e.message);
      return;
    }
    const body = String(d.text || "").replace(/\s+/g, " ").trim().slice(0, 500);
    if (!body) { new Notice("这一页没有可提取的文字，多半是整页扫描图"); return; }
    this.close();
    // 插件重载后，已打开的 leaf 仍挂着旧类实例，instanceof 会认不出来，改用能力判断
    const leaf = this.app.workspace.getLeavesOfType(VIEW_TYPE)[0];
    const view = leaf && leaf.view;
    if (!view || typeof view.doAsk !== "function" || !view.askInput) {
      new Notice("先打开 AI 书库面板再问");
      return;
    }
    const q = `《${book}》p.${page} 这一页在讲什么？只讲要点，300 字以内：${body}`;
    view.askInput.value = q;
    view.doAsk(q, { ...this.hit, page_start: page, text: body });
  }

  step(d) {
    const next = this.page + d;
    if (next < 1) return;
    if (this.pages && next > this.pages) return;
    this.page = next;
    // 换页了，上一页那段高亮没意义
    this.hl = "";
    this.focus = false;
    if (this.focusBtn) this.focusBtn.style.display = "none";
    this.load();
  }

  onClose() {
    this.req++;
    this.contentEl.empty();
    this.modalEl.removeClass("ailib-pg-wide");
    if (this.obj) { URL.revokeObjectURL(this.obj); this.obj = ""; }
  }
}

class AilibSettingTab extends PluginSettingTab {
  constructor(app, plugin) {
    super(app, plugin);
    this.plugin = plugin;
  }

  display() {
    const { containerEl } = this;
    containerEl.empty();
    containerEl.createEl("h2", { text: "AI 书库" });

    new Setting(containerEl)
      .setName("服务地址")
      .setDesc("本机检索服务，默认 5077 端口")
      .addText((t) => t
        .setPlaceholder(DEFAULT_BASE)
        .setValue(this.plugin.settings.baseUrl)
        .onChange(async (v) => {
          this.plugin.settings.baseUrl = v.trim() || DEFAULT_BASE;
          await this.plugin.saveSettings();
        }));

    new Setting(containerEl)
      .setName("检索条数")
      .setDesc("一次取几条")
      .addText((t) => t
        .setPlaceholder("10")
        .setValue(String(this.plugin.settings.topK))
        .onChange(async (v) => {
          const n = parseInt(v, 10);
          this.plugin.settings.topK = Number.isFinite(n) && n > 0 ? n : 10;
          await this.plugin.saveSettings();
        }));
  }
}

/* ---------------- 插件 ---------------- */

module.exports = class AilibPlugin extends Plugin {
  async onload() {
    await this.loadSettings();
    this.lastSession = "";
    this.lastQuestion = "";

    this.registerView(VIEW_TYPE, (leaf) => new AilibView(leaf, this));

    // 侧栏拿到焦点后 getActiveViewOfType 会返回 null，
    // 记一个「最后一次活动的笔记」，插入时才不会插错文件。
    this.lastMd = null;
    this.registerEvent(this.app.workspace.on("active-leaf-change", (leaf) => {
      if (leaf && leaf.view instanceof MarkdownView) this.lastMd = leaf.view;
    }));

    this.addRibbonIcon("library", "AI 书库", () => this.activateView());

    this.addCommand({
      id: "open-panel",
      name: "打开面板",
      callback: () => this.activateView(),
    });

    this.addCommand({
      id: "ask-selection",
      name: "就选中的文字提问",
      editorCallback: async (editor) => {
        const sel = editor.getSelection();
        if (!sel || !sel.trim()) {
          new Notice("先选中一段文字");
          return;
        }
        await this.activateView();
        const view = this.getView();
        if (!view) return;
        view.askInput.value = sel.trim();
        view.doAsk(sel.trim());
      },
    });

    this.addCommand({
      id: "insert-selection-quote",
      name: "把选中文字存成书库问题",
      editorCallback: async (editor) => {
        const sel = editor.getSelection();
        if (!sel || !sel.trim()) {
          new Notice("先选中一段文字");
          return;
        }
        editor.replaceSelection(`\n\n## 待查\n\n${sel.trim()}\n`);
        new Notice("已留在这篇笔记里，提问请用「就选中的文字提问」");
      },
    });

    this.addSettingTab(new AilibSettingTab(this.app, this));
  }

  onunload() {
    this.app.workspace.detachLeavesOfType(VIEW_TYPE);
  }

  getView() {
    const leaves = this.app.workspace.getLeavesOfType(VIEW_TYPE);
    return leaves.length ? leaves[0].view : null;
  }

  async activateView() {
    const { workspace } = this.app;
    let leaf = workspace.getLeavesOfType(VIEW_TYPE)[0];
    if (!leaf) {
      leaf = workspace.getRightLeaf(false) || workspace.getRightLeaf(true) || workspace.getLeaf("tab");
      await leaf.setViewState({ type: VIEW_TYPE, active: true });
    }
    workspace.revealLeaf(leaf);
    return leaf;
  }

  async loadSettings() {
    this.settings = Object.assign({ baseUrl: DEFAULT_BASE, topK: 10 }, await this.loadData());
  }

  async saveSettings() {
    await this.saveData(this.settings);
  }
};
