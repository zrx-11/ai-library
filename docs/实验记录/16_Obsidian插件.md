# 16 Obsidian 插件：把书库做成原生命令

## 16.1 内嵌这条路走到哪了

前面几节做的是"把检索页塞进 Obsidian"：vault 里放 `AI问答/书库入口.md`，笔记里回链 `http://127.0.0.1:5077/rag?q=...`；Web Viewer 的 `openExternalURLs` 关掉就在内嵌窗口里打开，开着就跳系统浏览器。

能用，但有三条硬边界：

1. 键盘：`Ctrl+F` 是 Obsidian 的全局搜索，不是页面的；`Ctrl+C` 复制结果经常被编辑器抢走。
2. 落盘：页面里的结果没法"插入到当前笔记"，只能存成新笔记再手动搬。
3. 单向：书库 → 笔记通了，笔记 → 书库没通。读到一段想追问，只能复制粘贴到网页。

这三条不是调样式能解决的，是 Web Viewer 本身的限制。

## 16.2 现有插件能不能联动

逐个看了一遍：

| 插件 | 能不能用 | 说明 |
| --- | --- | --- |
| Web Viewer | 已在用 | 内嵌网页，受 16.1 三条限制 |
| Hearth | 只能放链接 | 首页卡片，点了还是跳走 |
| BRAT | 能装 beta 插件 | 我们自做的插件若放到 GitHub，可用它装 |
| Remotely Save | 无关 | 同步笔记，不碰书库 |
| Weave EPUB Reader | 潜在联动点 | 它在 Obsidian 里读书（EPUB/TXT/CBZ/PDF），书库在另一套索引里；两边书是同一批，但没打通 |
| Excel / Mermaid / PDF 导出 | 无关 | 各管各的 |

结论：**没有现成插件能承担"检索 + 提问"这件事**。Weave 是唯一有想象空间的（读到某段直接问），但它没有对外 API，接不进去。

## 16.3 自做一个：AI 书库

一个本地插件，装进 `.obsidian/plugins/ai-library/`，三件事：

1. **右侧栏面板**：输入关键词 → 调 `/api/rag_search` → 列命中卡片（书名 · 章节 · 页码 + 正文前几行），每条两个按钮「插入笔记」「问这条」。
2. **底部提问**：就着面板里的上下文问 DeepTutor，答案在面板里流式出来；带「接着上轮」开关，勾上就复用上一轮的 session。
3. **三条命令**（命令面板搜「AI 书库」）：
   - `打开面板`
   - `就选中的文字提问`：取当前选区，切到侧栏提问，答案留在面板
   - `把选中文字存成书库问题`：在笔记里留一段「## 待查」，方便回头问

插入的引用格式：

```markdown
> 第6 章支持向量机
> 接着给出了完整的 SMO 算法……
>
> —— 机器学习实战，1.0，p.117
```

## 16.4 三个必须处理的点

### 16.4.1 CORS

Obsidian 的页面 origin 是 `app://obsidian.md`，请求 `http://127.0.0.1:5077` 端口不同即跨域，Flask 默认不放行，`fetch` 直接 `Failed to fetch`。

`app.py` 的 `after_request` 里对 `/api/` 路径放开：

```python
resp.headers["Access-Control-Allow-Origin"] = "*"
resp.headers["Access-Control-Allow-Headers"] = "content-type"
resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
```

只对 API 放开，页面本身仍走同源，不影响别的。

### 16.4.2 插入目标

侧栏拿到焦点之后，`getActiveViewOfType(MarkdownView)` 返回 `null`，`editor.getCursor()` 会停在 `{0,0}`——第一版直接把引用插到了文件开头（连 frontmatter 前面都插过）。

处理分两层：

1. `active-leaf-change` 时记一个 `lastMd`（最后一次活动的笔记视图），侧栏里插入时用它兜底；
2. 再看 `editor.hasFocus()`：有焦点插光标，没焦点追加到文末。侧栏点按钮时编辑器必然没焦点，所以实际走的是文末追加，符合"攒一条摘录"的用法。

### 16.4.3 公式

DeepTutor 用 `\(...\)` 和 `\[...\]` 写公式，Obsidian 的 MathJax 只认 `$...$` 和 `$$...$$`。不转换的话，答案里全是 `K(x_i,x_j)` 这样的裸文本。

`normalizeMath()` 在渲染前做两次替换，实测一条含对偶问题的答案渲染出 22 个 `mjx-container` 节点。

## 16.5 实测

| 项 | 结果 |
| --- | --- |
| 插件加载 | 三条命令全部注册，面板可开 |
| 检索 | 10 条 / 807 ms（服务已预热） |
| 问这条 | 697 字，答案切题（把命中块原文带进了问题） |
| 插入 | 侧栏点插入 → 追加到文末；笔记前台插入 → 光标处 |
| 公式 | 22 个 MathJax 节点，对偶问题正常排版 |
| 面板宽度 | 首次打开很窄（约 190px），CSS 给了 `min-width: 320px` |

面板截图见 `figs/UI_Obsidian插件_面板.png`（检索结果）、`UI_Obsidian插件_问答.png`（答案与引用）、`UI_Obsidian插件_公式.png`（MathJax）。

## 16.6 装到别的 vault

插件源码放在仓库的 `obsidian-plugin/`。换 vault 或换机器时：

1. 双击 `install-plugin.bat`（默认装到 `D:\.md`，别的 vault 用 `install-plugin.bat -Vault E:\某vault`）；
2. 它会复制三个文件到 `<vault>\.obsidian\plugins\ai-library\`，并把 `ai-library` 加进 `community-plugins.json`；
3. 重启 Obsidian。

前提是书库服务在跑（`个人书库` 快捷方式或 `start-ailib.bat`），否则面板会报"检索失败"。

## 16.7 仍然没有的

1. 面板宽度靠 CSS 兜底，Obsidian 自己记的是上一次拖出来的宽度，第一次会窄。
2. 插件只连本机 `127.0.0.1`，`isDesktopOnly: true`。手机端 Obsidian 连不上，要用得把服务开到局域网并改地址。
3. 还没做的：结果卡片上放"打开原书页"（书库里有 PDF/TXT 阅读器，`/reader?...` 的深链没接）；和 Weave EPUB Reader 打通需要它提供 API，目前没有。
4. 没有做"整篇笔记当上下文提问"，只做了选中段落。整篇要截断、要控 token，还没设计。
