# 14 本地启动与 Obsidian 对接

2026-12-02

## 14.1 启动这件事的实际情况

之前一直是我在终端里起进程，用户拿到的是一堆命令。要让人真的用起来，得有一个双击就能跑的东西。写的时候踩了两个坑，都不是逻辑问题，是 Windows 命令行的编码问题。

### 14.1.1 坑一：cmd 读不懂带中文的 UTF-8 批处理

第一版写的是 `启动.bat`，里面 `echo` 中文、文件名也是中文。双击之后报一串

```
'77"' is not recognized as an internal or external command
'端口无监听。' is not recognized as ...
```

原因是 cmd 解析 `.bat` 用的是当前代码页（GBK），而文件是 UTF-8。`chcp 65001` 只改输出，不改 cmd 读文件的解码方式。中文里的全角括号、逗号被 GBK 解码后变成乱字节，把 `echo` 那一行切断，后半截就当命令执行了。

加 BOM 也没用。`start.bat` 之所以能用，是因为它足够简单，没踩到会被切断的字符组合——不是它做对了。

### 14.1.2 坑二：powershell 不在 PATH 里

改成 `.bat` 只负责转发、正文写进 `.ps1`（PowerShell 脚本有 BOM 时能正确读 UTF-8 中文），结果又报 `'powershell' is not recognized`。这台机器 PATH 里没有 `C:\Windows\System32\WindowsPowerShell\v1.0`——正常 Windows 是有的，是当前沙箱环境改过 PATH。

两条一起处理：`.bat` 用绝对路径调 `%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe`，不再依赖 PATH；`.ps1` 存成带 BOM 的 UTF-8，中文正常。

## 14.2 三个脚本

| 文件 | 作用 | 什么时候用 |
| --- | --- | --- |
| `start-ailib.bat` | 前台启动，留一个窗口看日志 | 平时双击 |
| `start-ailib-silent.vbs` | 无窗口，日志写 `logs\app.log` | 想让它安静在后台跑 |
| `stop-ailib.bat` | 按端口 5077 找进程并结束 | 服务卡住或要换代码 |

真正干活的是 `start-ailib.ps1`，`.bat` 只是个壳。

启动脚本做了四件事：查 venv 在不在、查 DeepTutor 在不在（不在就警告但继续跑）、清掉占着 5077 的上一个自己、设好 `PORT` / `DEEPTUTOR_ROOT` / `DEEPTUTOR_PYTHON` / `AILIB_OPEN_BROWSER`。

桌面快捷方式 `个人书库.lnk` 指向 `start-ailib.bat`，图标取 venv 里的 python。

### 14.2.1 端口写死成 5077 的原因

`app.py` 原来把 5000 硬编码在横幅和 `webbrowser.open` 里，`PORT` 环境变量只影响 `app.run`，浏览器还是会开到 5000。改成从 `PORT` 读，横幅、自动打开的地址、实际监听的端口三处一致。固定 5077 是为了避开 5000 上可能残留的旧实例，也让书签和 Obsidian 里的地址能长期有效。

## 14.3 存笔记：把答案落进 vault

书库页的答案头部加了「存笔记」，把这一轮问答写成 Markdown，落到 `D:\.md\AI问答\`。

路径可用环境变量 `AILIB_OBSIDIAN_DIR` 改，默认是你现在开着的那个 vault（从 `%APPDATA%\obsidian\obsidian.json` 里读到的 `D:\.md`）。

### 14.3.1 写入的格式

```markdown
---
title: "支持向量机的核技巧是什么"
asked: 2026-12-02 21:10:08
kb: "ai-library-全库"
book: "机器学习-周志华-书签带目录"
tags: [AI问答, 书库]
---

# 支持向量机的核技巧是什么

（DeepTutor 的答案原文，公式和表格原样保留）

## 检索来源

- 《机器学习-周志华-书签带目录》 · 6.3 · p.141
  - 原文：`D:\library\x.pdf`
```

`title` 用 JSON 转义，问题里带冒号、引号也不会破坏 frontmatter。文件名是 `时间戳-问题前 36 字.md`，Windows 非法字符替换成 `-`。

### 14.3.2 实测

两次写盘：

1. 带两条引用的一次，frontmatter、引用列表、原文路径都对；文件名 `20261202-211008-支持向量机的核技巧是什么.md`。
2. 带表格和 `$$` 多行公式的一次，表格的竖线和公式里的 `\|x_i-x_j\|` 一字未改。

写完立刻在 Obsidian 里能看到（vault 是同一个目录，Obsidian 自动刷新）。测试文件已删除，`AI问答` 目录留着。

## 14.4 在线部署：判断与理由

先说结论：**这条路对你的用法不划算，不建议做。**

理由有三条，按重要性排：

1. 检索索引 21.56 GB、337,322 个块。要把检索搬上云，索引得整包上传，之后每次加书都要重传。Render 免费实例的磁盘是临时的，重启即清空，要持久化得买 Disk。
2. 问答要调 DeepTutor，它在本机 `D:\AI-Projects\DeepTutor`，还依赖本地 workspace 库和 8001 后端。云端跑就得把 DeepTutor 也部署一遍，配置两份，出问题两头查。
3. 你真正缺的不是"在别的地方打开"，是"不用每次敲命令"。这一条已经由双击脚本解决了。

如果确实需要在外网打开，成本从低到高：

- **Tailscale**（推荐）：装两端，外面用 `http://<tailscale-ip>:5077` 访问，不动代码，不暴露公网。
- **Cloudflare Tunnel**：一条命令把 5077 映射到域名，但等于把书库开在公网，`AILIB_PASSWORD` 必须设，否则任何人可读写。
- **VPS 部署**：`Dockerfile` 已有，`render.yaml` 也在，但要把索引和 DeepTutor 一起搬，维护成本最高。

`render.yaml` 和 `Dockerfile` 我没删，留着当备选，但它们解决不了本地 DeepTutor 依赖。

## 14.5 笔记进书库：可行，但这轮没做

你的 vault 有 6,381 个 `.md`、392.9 MB，放在 `D:\.md`。把它当知识源接进检索，技术上走得通，但和现在的索引流程不是一套东西：

1. 现有索引是 PDF/TXT 抽正文 → 结构感知分块 → bge-m3 三表征。`.md` 没有页码，章节靠 `#` 标题层级，得单独写一个 markdown 分块器。
2. 分块后要重跑 embed，6,381 篇的量估计新增十几万块，索引从 337,322 涨到 50 万上下，磁盘多占几百 MB，全量重建一次要几小时。
3. 现有评测指标 `.5933/.7133/.7352` 是在"只含 292 本书"的语料上算的。混进笔记之后，指标含义变了，得单独分一组评测。

三种接法，按侵入性排：

| 接法 | 改动 | 代价 |
| --- | --- | --- |
| 笔记单独成一个索引分区，检索时可选「书 / 笔记 / 全部」 | 改抽取 + 建索引 + 前端加一个范围开关 | 中，需重建一次索引 |
| 笔记直接并进全库索引 | 同上，但少一个开关 | 低，但书与笔记混排，引用里会分不清来源 |
| 只给 DeepTutor 注册一个新 KB 指向 vault | 写一个 markdown provider | 低，但绕开了 ai-library 的索引，等于两套检索 |

我倾向第一种：范围开关能让"查教材"和"查自己的笔记"分开，混在一起反而难用。

这轮没动手，因为要重建索引、会改动现有评测口径，属于会返工的活，等你点头再做。

## 14.6 这一轮的改动清单

| 文件 | 改动 |
| --- | --- |
| `app.py` | 启动横幅与自动打开改用 `PORT`；新增 `POST /api/save_note` |
| `templates/rag_search.html` | 答案工具条加「存笔记」；`LAST` 增 `kb` / `book` 字段并随 localStorage 存取 |
| `start-ailib.ps1` | 新增，启动主逻辑 |
| `start-ailib.bat` / `stop-ailib.bat` | 新增，纯 ASCII 转发 |
| `start-ailib-silent.vbs` | 新增，无窗口启动 |
| `个人书库.lnk` | 桌面快捷方式 |

## 14.7 联动：两边都能跳

前面 14.3 是单向的——答案能落进 vault，但从笔记回不到书库，也不知道刚存的文件叫什么。补三处。

### 14.7.1 笔记里带回链

`/api/save_note` 写出的 frontmatter 多一个 `source` 字段，值是 `http://127.0.0.1:5077/rag?q=<问题>`；正文末尾再加一行「回到书库看这一问」。点开就是当时那个问题，检索页的 `?q=` 参数本来就支持预填。

### 14.7.2 存完直接跳过去

答案工具条在保存成功后多出一个「在 Obsidian 打开」，用 `obsidian://open?path=<编码后的绝对路径>` 唤起客户端。

实测：点击后 Obsidian 起来，窗口标题变成 `20261202-220728-支持向量机的核技巧是什么 - .md - Obsidian 1.15.1`，正文就是刚存的那份。

### 14.7.3 vault 里放一个入口

`D:\.md\AI问答\书库入口.md`，写了检索页地址、Web Viewer 的用法、笔记落在哪、怎么回书库。

这里有个开关值得自己定：Web Viewer 设置里的「Open external URLs」现在是开的，点笔记里的 `http://127.0.0.1:5077/...` 会用系统浏览器打开；关掉之后同一台机器上会在 Obsidian 内嵌窗口里打开。两种都行，前者界面宽，后者不用切窗口。

### 14.7.4 顺手修的一处样式

加了「在 Obsidian 打开」之后，五颗按钮把工具条挤成了竖排（"复 制"、"存 笔 记"）。原因是 `meta` 文本里塞了完整文件名，把 `.asktools` 压没了。三处一起改：`.asktools` 加 `flex: 0 0 auto`、按钮加 `white-space: nowrap`、`#askMeta` 截断加省略号；文件名从 `meta` 里拿掉，改放按钮的 `title`。现在是一行平铺。

## 14.8 窄屏：进 Obsidian 内嵌窗口之后

14.7 里留了一个开关——关掉「Open external URLs」，检索页就在 Obsidian 的 Web Viewer 里打开。窗口宽度取决于侧栏拖多宽，常见是 400–800px。而模板原本只有 `max-width: 920px` 一条约束，窄到 700px 以下就开始难看了：输入框和按钮挤成两行、`meta` 把工具条压没、表格横向顶出屏幕。这一节是补这一刀。

### 14.8.1 两档断点

只写 `760px` 和 `520px` 两档，不追设备名。

1. `760px`：`.wrap` 左右留白收到 14px；搜索行改成 `flex: 1 1 100%`，输入框独占一行，按钮换到下一行贴左；`.askh` 允许换行；`#askMeta` 独占一行（`order: 3`），不再抢按钮的位置；`.asktools` 左对齐并允许换行；表格改 `display: block; overflow-x: auto`，用滚动条兜住宽表。
2. `520px`：标题 18px、`.sub` 12px、标签 10.5px；`.askbar` 整体换行、按钮 `nowrap`、右侧 hint 独占一行；追问框从横排改竖排；表格字号 12px。

数值是量出来的，不是拍的。760 宽下正文块高 150px、点开「展开全文」后 344px；420 宽下 `.askBox` 宽 377px、工具条 200×22px 一行放得下四颗按钮。

### 14.8.2 命中块「展开全文」

原来每块正文靠 `-webkit-line-clamp` 截到固定高度，窄屏下被截掉的更多，用户看不到块尾。改成只判断溢出再出按钮。

1. 样式：`.text` 保留 `max-height`，底部加一层 26px 的白色渐变遮罩；`.text.open` 去掉高度限制并隐藏遮罩。
2. 逻辑：`fitText()` 在 `render()` 末尾统一遍历，`scrollHeight > clientHeight + 4` 才把按钮显示出来——不溢出的块不浪费一行。
3. 交互：`toggleText(btn)` 切 `.open`、文案在「展开全文 / 收起」之间换；收起时 `scrollIntoView({block:'nearest'})`，避免视线跳走。

顺带把 `.blkact` 从「有 id 才有操作条」改成总是生成：没有 `id` 的块给不出引用跳转，但「展开全文」仍然需要。

实测 760 宽：10 个块、9 个展开按钮可见（剩下一块本来就没超）、点击后 `150 -> 344`、横向溢出 0。

### 14.8.3 流式里的公式源码

这一条是被截图逼出来的。420 宽、流式进行中截了一张，整屏都是 `\boldsymbol{x}_i^\top`、`\begin{aligned}` 这种源码——KaTeX 只在 `end` 事件到达后统一渲染一次，中间过程没有公式，只有 LaTeX。

加 `stripMath(s)`：`$$...$$` 换成 ` ▢ `、未闭合的 `$$` 换成 ` ▢ `、行内 `$...$` 换成 ` ⋯ `。`paint()` 走 `mdLite(stripMath(text))`，`end` 之后仍旧走完整的 `mdLite(text)` + KaTeX。

实测：流式中 `askBody` 里反斜杠计数为 0；`end` 后 52 个 `.katex` 节点，对偶问题的 `min` 式正常排版。

### 14.8.4 单行 `$$` 会吞掉后面一整段

复测窄屏时发现「2. 关键观察」这个标题没渲染成标题，而是原样印着 `##`。查 `mdLite` 的攒块逻辑：`mathBuf` 只在「后续某行以 `$$` 结尾」时才闭合，而 `$$...$$` 写在同一行时，开启那一行自己就闭合了，计数器却没收到信号。

于是这一行之后的所有内容——包括标题、正文——都被塞进 `mathblk`，直到撞上下一个以 `$$` 结尾的行。修法是开启时先判一次：`t.length > 4 && t.endsWith('$$')` 就地输出，不进 `mathBuf`。

修完复测：`## 2.` 变成 `<h2>`，同一次回答的 `.katex` 节点从 38 涨到 52。

### 14.8.5 改模板不用重启

在此之前每改一次模板就要重启进程，再等 95–115 s 索引预热——一轮调样式要十分钟。加两行：`app.config["TEMPLATES_AUTO_RELOAD"] = True`、`app.jinja_env.auto_reload = True`。

注意这条只管模板。改 `app.py` 仍然要重启，Python 模块不会自己重载。

### 14.8.6 这一轮的改动清单

| 文件 | 改动 |
| --- | --- |
| `templates/rag_search.html` | 760/520 两档媒体查询；`.text` 渐隐遮罩与 `.open`；`fitText()` / `toggleText()`；`stripMath()` 与 `paint()` 改走占位；`mdLite` 修单行 `$$` 闭合 |
| `app.py` | `TEMPLATES_AUTO_RELOAD` 与 `jinja_env.auto_reload` |
| `docs/实验记录/figs/` | 新增 `UI_窄屏_760.png`、`UI_窄屏_760_展开.png`、`UI_窄屏_420.png`、`UI_窄屏_420_答案.png` |

### 14.8.7 仍然没解决的

1. 首字仍有 6–13 s 空窗：起进程、载入 workspace、第一轮检索都在这段里。要压下去只能让 DeepTutor 常驻后端（8001）再走 HTTP，这轮没做。
2. `_ask_lock` 是串行的，第二个人同时问会排队。
3. 引用 chip 可点比例不高（8 条里跳 2 条）。根因不在页面——DeepTutor 会自己重新检索一遍，命中的块和页面上这 10 条重合少。已加「书名 + 页码」兜底，但兜不住它没引的那些。