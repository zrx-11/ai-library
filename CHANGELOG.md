# 变更记录

按时间倒序，只记影响使用或值得回看的内容。


## 2026-12-27 v1.1.1：便携版问答提速（SSE 流式 + 客户端复用 + 启动预热）

- `agent_dt.py` 新增 `dt_run_api_stream()`：API 直连模式边收模型分片边产出 `chunk` 事件，结束时保存笔记并返回 `done` 事件；首包前失败自动回退非流式请求。
- `app.py` 的 `/api/deeptutor` 支持 `stream: true`（或 `Accept: text/event-stream`）返回 SSE；原有普通 JSON 请求保持兼容。保存设置后后台预热 `openai` SDK 与客户端。
- `agent.py` 复用 OpenAI 客户端（连接池/TLS 会话，LRU 4 个配置），设置变化时自动切换；新增 `warmup()`；`portable_server.py` 启动时后台预热。
- 前端 `templates/index.html` + `static/answers.js`：DeepTutor 面板改为流式渲染（状态提示、逐字/分段 Markdown 与公式渲染、跟随滚动），流式完成后仍显示笔记链接；`chatWith` 兼容普通 JSON 返回的 `text` 字段与附加元数据。
- 便携包版本升到 v1.1.1：Windows PyInstaller EXE 重新构建并实跑验证流式；Android `versionCode 3 / versionName 1.1.1`，rootfs 标记升为 `zhishu-ubuntu2404-py312-v3`（覆盖安装后重新释放新版运行环境），APK 重新签名并校验结构；Android 真机尚未复测 v1.1.1。
- 测试新增流式分片、SSE 接口和客户端复用 3 项，pytest `153 passed`；本地模拟 OpenAI 接口端到端验证（非真实 API 耗时）：源码服务首包 0.95s、第二问 0.28s，Windows 便携 EXE 首包 0.46s（服务端每 0.25s 模拟一片）。


## 2026-12-22 v1.1.0：内置 DeepTutor / LearnHarness API 与 Windows / Android 便携版

- 新增 `portable_server.py`（便携版统一启动入口与内置 API 直连）、`learnharness_builtin.py` + `templates/learnharness.html`（内置 LearnHarness 学习工作台），并扩展 `agent_dt.py` 支持 OpenAI 兼容 API 直连 DeepTutor 全部模式。
- 发布 Windows x64 便携 ZIP 与 Android arm64 单 APK（PRoot + Ubuntu 24.04 rootfs，免 root / 免 Termux）；修复 Android rootfs 中 13 本古籍中文文件名问题。
- 新增 `portable/`：Windows PyInstaller spec、Android manifest / Java / `build_apk.sh`、图标、方案调研与验证记录；`AGENTS.md` 补充开发约定。
- 2026-12-27 用户反馈已在 Android 真机安装并正常使用；问答响应偏慢待优化（当前 `dt_run_api` 为整段收流后 JSON 返回，页面无法逐字流式显示）。


## 2026-12-03 夜十五：接第二家 OCR（Xiaomi-OCR-0），界面可选

### 改动

- 新增 `ocr_xiaomi.py`：小米 Xiaomi-OCR-0 0.8B（Apache-2.0，bf16 1.67 GB，基座 Qwen3.5-0.8B，18 层 linear attention + 6 层 full attention）。接口与 `ocr_vlm.py` 对齐（`available/missing/ocr/stats`），懒加载、闲置 300 秒卸载；`_clean()` 把模型习惯的 `\(...\)` / `\[...\]` 换成 KaTeX 认的 `$...$` / `$$...$$`，清掉 `\tag{n}`。
- `problems.py` 从单后端改成注册表：`_BACKENDS = {glm, xiaomi, pix2tex}`，`auto` 按 glm → xiaomi → pix2tex 挑；`ocr_available/missing/latex/name` 全部支持可选 `backend` 参数，老调用点不用改；新增 `list_backends()`。
- `app.py`：`/api/upload_problem` 接受表单 `engine`（glm/xiaomi/pix2tex），`/api/ocr_status` 返回 `engines` 列表与两家各自的 `stats()`，首页把 `ocr_engines`、`ocr_default` 传给模板。
- `templates/index.html`：题目页签加模型下拉框（带「未就绪」标记），选中值存 `localStorage`，上传时随表单发 `engine`；提示行按选中的模型给不同耗时预期，选到不可用的后端置灰按钮。
- `scripts/download_ocr_model.py` 取代 `download_glmocr.py`，支持 `--model glm|xiaomi|all`、`--dest`；README 三处引用同步改。`.gitignore` 补 `models/Xiaomi-OCR-0/`。
- 修 GLM 后端的三个问题：
  1. `_generate()` 没套 `torch.inference_mode()`，长图 prefill 的中间激活留在计算图里，8 GB 卡被顶到 14.4 GB 才 OOM；包上后同图峰值 2.93 GB。
  2. 新增 `MIN_SIDE=480`：235×192 的公式图只分到 48 个视觉 token，模型只吐一个 `$`，放大后正常。
  3. `text` 模式结果不足 4 字符时自动用 `formula` 提示词重跑一次——纯公式条用 `Text Recognition:` 会失败，`Formula Recognition:` 才对。
- 补 `docs/实验记录/23_Xiaomi-OCR接入与双后端.md`。

### 结果

- 公式：8 张（4 式 × 干净/劣化）两家全对，LaTeX 写法略有差异，渲染一致。
- 中文题块：两家都完整；小米的 `$[0, 2\pi]$` 更规范。
- 代码截图（53 行 Python，深色主题）：GLM 漏 35 行（553 字符），还把 `idx(i+1, j)` / `idx(i-1, j)` 抄成同一个 `idx(i, j)`；小米 1562 字符全出，下标正确，只是每行之间插空行。
- 速度：小图 GLM 0.4–1.4 s vs 小米 3.4–11.7 s；全屏代码图 7.4 s vs 82.6 s。
- 显存峰值：GLM 2.93 GB，小米 1.94 GB。
- 小米慢在 decode：缺 `causal_conv1d` / `flash-linear-attention`，linear attention 走参考实现，约 150 ms/token。试装 `triton-windows 3.5.1` + `flash-linear-attention` 0.6.0/0.3.2，wheel 里没有 `fla.ops`，已全部卸载。
- 端到端：`engine=xiaomi` 与 `engine=glm` 两次上传分别拿到积分式与中文题块，`engine` 字段生效。


## 2026-12-03 夜十四：把 OCR 换成 GLM-OCR 0.9B

### 改动

- `ocr_vlm.py` 整个重写：原壳是给 MiniCPM-OCR 留的、模型从没落地，现在接智谱 GLM-OCR 0.9B（MIT，2.53 GB bf16）。对外接口 `available/missing/ocr/stats` 不变，`problems.py` 的调用行没动。
- 修视觉塔的 `Conv3d` 补丁模块：kernel=(2,14,14)、stride 同核，等价于一次 `(N,588)@(588,1024)` 矩阵乘。原实现在 Windows + cuDNN + sm_120 上要 8.76 s，换成 matmul 后 0.2 ms，余弦相似度 0.999997。
- 自己写带 `DynamicCache` 的贪心解码：transformers 5.24.1 的 `generate()` 对 glm_ocr 没接上 KV cache，每步重算全长前缀（1038 token 前缀 1893 ms/token）；改后 20 ms/token。
- 图片长边超过 1280 先缩小（`AILIB_OCR_MAX_SIDE` 可调），patch 数直接影响 prefill 耗时。
- `problems.py`：`ocr_name()` 改「GLM-OCR 0.9B」，auto 分支仍是「模型在就用 VLM，否则退回 pix2tex」，pix2tex 留作兜底。
- `templates/index.html`：题目卡片按 `$…$` / `$$…$$` 切开渲染，不再整段丢给 `katex.render()`；补上缺失的 katex CSS（原来只引了 js，MathML 备用层和正常层同时显示，公式重影）；OCR 提示改成「首次加载 10–30 秒，之后 1–3 秒」。
- `app.py`：上传失败时的提示改成指向 `models/GLM-OCR`。
- 补 `docs/实验记录/22_GLM-OCR接入.md`。

### 结果

- 准确率：4 张干净公式 + 4 张劣化版，pix2tex 只对 1 张（a→∂、c/d→C/Q、dx→Q X、n→η），GLM-OCR 全对；中文题干夹公式的整块也正确。
- 速度：单张公式 0.5–1.2 s（缓存热），整页截图 1.2–3.1 s；接口首次调用 8.72 s（含加载），第二张 1.32 s，冷启动最慢一次 25.6 s。
- 显存：峰值 2.37 GB。
- 权重来源：HF 直连实测 0.01 MB/s 拉不动，改 ModelScope 镜像 `ZhipuAI/GLM-OCR`，32 MB/s。


## 2026-12-03 夜十三：手机进来，OCR 先别撒谎

### 改动

- `problems.py`：`ocr_available()` 不再只 `import pix2tex` 就判可用，改成按真实 import 链查 `pix2tex` + `torchvision`（`importlib.util.find_spec`，不加载 DLL）；缺件时把名字写进 `_ERR`。
- 补装 `torchvision 0.24.1+cu128`（与 torch 2.9.1 对版，9.6 MB）。pix2tex 的依赖表里本来就没有 torchvision，这是「装好了却一点就炸」的根。
- `app.py`：抽 `lan_ip()`；新增 `GET /lan`（手机访问页）与 `GET /api/lan_qr.svg`（地址二维码）；`index.html` 多传一个 `ocr_tip`，缺件时页面直接写缺什么。
- 新增 `templates/lan.html`：局域网地址 + 二维码 + 一键复制 + 连不上时的排查顺序。
- 新增 `allow-lan.ps1` / `开放局域网.bat`：一条 `New-NetFirewallRule` 放行 TCP 5077，双击弹 UAC。
- 三套模板补移动端：`viewport-fit=cover`、输入框 16px、按钮最小高度、`dvh`；首页 ≤620px 侧栏换成底部标签栏（书架/链接/读书/题目/Agent/设置）；检索页搜索条 sticky、书页浮层铺满整屏；阅读页边距收窄、表格横滑。
- 补 `docs/实验记录/21_手机访问与OCR修复.md`。

### 结果

OCR：`ocr_available()` 返回 True，`ocr_missing()` 为空；模型实例化 0.8 s（权重已缓存）；对 `data/problems/eb8f…png` 实跑 42.2 s 出 LaTeX。

局域网：`/`、`/rag`、`/lan` 用 `10.150.156.229:5077` 请求均 200；二维码在 `/lan` 内联渲染。

移动端：390×844 下四个页面 `scrollWidth` 全等于 390，无横向溢出；桌面 1280 宽回归正常。

### 原因

OCR 报的是 `No module named 'torchvision'`，不是 pix2tex 没装。pix2tex 0.1.4 的 `Requires` 里确实没有 torchvision，但它 `cli` 一 import 就用——pip 的依赖表漏了这一环。

页面写「OCR 可用」而实际点不动，是 `ocr_available()` 的判据太宽：只看 `import pix2tex` 是否成功，等于只验证了「包装上了」，没验证「能不能跑」。

手机连不上不是 Flask 的锅：`host` 早就是 `0.0.0.0`，横幅也打印了内网地址。剩下的变量只有两个——Windows 防火墙的入站规则，和路由器/校园网有没有做设备隔离。


## 2026-12-03 夜十二：翻到原页之后，那一段自己亮起来

### 改动

- 新增 `page_locate.py`：在 PDF 某页里定位一段文字。按行走、由长到短搜，跳过页码行；命中后按字数往下补行，让高亮盖住整段而不是半句。
- `app.py`：`GET /api/book_page` 加 `hl`（要高亮的原文）、`focus=1`（裁到那段）、`zoom`（80–240 dpi）；响应头加 `X-Hl`、`X-Focus`。
- `templates/rag_search.html`：浮层加「只看这段」「放大」；图片改用 fetch 拿 blob 以读 `X-Hl`；翻页清高亮；接管 `Esc` 与 `←/→`。
- Obsidian 插件：`PageModal` 加同样两颗按钮，`this.hl` 取自 `hit.text`。
- 补 `docs/实验记录/20_原页高亮定位.md`。

### 结果

接口：机器学习实战 p.117 `X-Hl=1`，聚焦图 100 KB；周志华《机器学习》p.155 高亮落在 6.7「阅读材料」段。

前端：整页 814×1128 带黄底，只看这段 687×243，放大 937×332，方向键 `p.117→p.118`，Esc 关闭。

Obsidian：按钮齐全，聚焦 687×243。

### 原因

对照 PDF.chat、ChatPDF、JAI PDF 的说法，同类产品的引用都是「跳到那一页并高亮那一段」。我们只做到跳到那一页，用户还得自己在一整页字里找。

### 踩坑

1. 整段压缩后直接 `search_for`，跨页眉和正文的长串被拆成十几个词，外接框落在页眉（y 52–90，正文从 150 才开始）。改成按行走、跳过短行。
2. 只高亮命中片段，往往只盖住第一行半句，下面还是得自己找。加 `rows_for()` 按字数补行。
3. **Obsidian 1.15.1 热重载不换 bundle**。改完 `main.js` 后，disable/enable、unload/load、detach leaf 重开面板全试过，跑的还是旧类；只有重启进程才换。这个坑值得记住，以后改插件必须重启验证。


## 2026-12-03 夜十一：原页不再只是终点，能就这一页问

### 改动

- `app.py`：新增 `GET /api/book_page_text`，返回某页的文本（PDF 才有，EPUB 返回 415）。
- `templates/rag_search.html`：翻页浮层加「就这页问」「复制文字」；就这页问会取原文、关浮层、直接开一轮新问答。
- `templates/rag_search.html`：`mdLite` 里空行不再打断列表（有序列表被拆成多条 `<ol>`、编号全变 1 的问题）；`ul`/`ol` 混排按类型切换。新增 `cleanHitText()` 去掉块首的 `[书] 书名 > 版本`。
- Obsidian 插件：`PageModal` 加同样两颗按钮；模态框放宽到 940px（默认 560px 装不下一页书影）；「就这页问」改用能力判断找面板实例，不再 `instanceof`。
- 补 `docs/实验记录/19_原页可问.md`。

### 结果

网页端：检索 10 块 → 打开 p.117 → 点「就这页问」，7.85 s 出 565 字答案，四条要点都能在原页找到出处。列表编号恢复 1/2/3，带 `[书]` 前缀的块 0 条。

Obsidian：面板检索 10 条 843 ms，原页 `p.117 / 296`，点「就这页问」后问题自动填进提问框、答案开始流式返回。

### 原因

「看原书页」做完只能看。用户读到一半想问，得关掉浮层、回结果列表、自己摘一段话再提问，链路中间断着。这轮把原页变成提问的起点。

### 踩坑

1. 模型输出的列表项之间常夹空行，`mdLite` 见空行就收尾，四行拆成四个单条 `<ol>`，浏览器各自从 1 编号。
2. Obsidian 插件重载后，已打开的 leaf 仍挂旧类实例，`instanceof AilibView` 认不出来，走进「先打开面板」分支，表现是点了没反应。
3. Obsidian `.modal` 宽度由 `--modal-width` 决定，在 `contentEl` 上写 `width: 880px` 只会溢出被裁，书页右边切掉一截。要改 `this.modalEl` 的 class。
4. 重载插件后第一次点「就这页问」可能因为面板还没就绪而弹一次提示，再点就正常。


## 2026-12-03 夜十：检索结果直接翻到原书那一页

### 改动

- 新增 `book_files.py`：把索引里的书名折回 `D:\path\to\project\语料库\书库` 上的文件，292 本全部命中（285 PDF / 7 EPUB）。
- `app.py`：新增 `GET /api/book_resolve`（书名→文件信息）与 `GET /api/book_page`（渲染某页为 PNG）。
- `templates/rag_search.html`：命中块加「看原书 p.N」按钮；新增全屏翻页浮层，带上一页/下一页/关闭。
- Obsidian 插件：卡片加「看原页 p.N」，弹原生 `Modal` 翻页。
- 补 `docs/实验记录/18_看原书页.md`。

### 结果

10 个命中块出 10 个「看原书」按钮；点开是 814×1128 的页面图，页码 `p.117 / 296`，翻页到 `p.118`。单页渲染 0.07–0.11 s。292 个书名折回文件 100%。

### 原因

引用 chip 本身已经 6/6 可点（上一轮「8 条只跳 2 条」是过时结论）。真正断掉的是最后一公里：点引用只是高亮当前文字，看不到书的原页。

### 踩坑

1. Flask 重启后索引没预热，页面停在「正在加载索引」，`#list` 空着，看起来像前端坏了。
2. `Set-Location` 不改 Python 的 `sys.path`，Temp 里跑脚本 `import book_files` 直接 ModuleNotFoundError。
3. 索引页码是 1-based、PyMuPDF 是 0-based，差一页；另外印刷页码与物理页码还差几页（「机器学习实战」差 3 页，前面是封面版权页）。
4. 书名折回文件第一版只有 93.8%：12 个书名存成了完整文件名 `《书名》[译者]…`，6 个文件名带 `-476` 编号后缀。两条规则补上后到 100%。


## 2026-12-03 夜九：接入第三方 API（默认仍走官方）

### 改动

- DeepTutor 的 `model_catalog.json` 新增 `llm-profile-thirdparty`（`https://api.example.com/v1` / `deepseek-v4.1-flash-1017`），原官方 profile 原样保留，默认仍指向官方 `deepseek-chat`。
- 新增 `switch-model.bat` + `switch-model.ps1`：列出现有模型、一键切换、可选 `-Restart` 顺带重启服务。
- `start-ailib.ps1`：新增 `DEEPTUTOR_LLM_IDLE_TIMEOUT=20`。
- DeepTutor `openai_compat_provider.py`：流式空闲超时从写死 90 s 改成读环境变量（默认仍 90）。
- 补 `docs/实验记录/17_接入第三方API.md`。

### 结果

中转站直接打点：8 次请求里 7 次 2–3 s、1 次 66.7 s，另有一次 107 s。端到端首问从官方的 12.21 s 变成 25.82 s，追问从 4.64 s 变成 19.08 s。

### 原因

1000 万 tokens/天 是省额度，不是省时间。尖刺概率下，一轮问答 4–5 次模型调用几乎必撞，体验不稳，所以默认没换，做成可切。

### 踩坑

1. PowerShell 5.1 的 `Set-Content -Encoding UTF8` 写的是**带 BOM** 的 UTF-8，Python `json.load` 直接报 `Unexpected UTF-8 BOM`，等于把配置写坏。改用 `WriteAllText` + `UTF8Encoding($false)`。
2. DeepTutor 的空闲超时写死 90 s，排队 66 s 的请求会被静静等完，超过 90 s 会被掐断且**不抛异常**，上层重试根本不会触发。
3. `reasoning_effort: none` 在这个中转站上不降反升（107 s），不要用。


## 2026-12-03 夜八：Obsidian 原生插件「AI 书库」

### 改动

- 新增 `obsidian-plugin/`（`manifest.json` / `main.js` / `styles.css`）：右侧栏面板，检索书库、结果插进笔记、就地流式问 DeepTutor；命令三条（打开面板 / 就选中文字提问 / 把选中文字存成书库问题）。
- `app.py`：`after_request` 对 `/api/` 放开 CORS（Obsidian 的 origin 是 `app://obsidian.md`，端口不同即跨域）。
- 新增 `install-plugin.bat` + `install-plugin.ps1`：把插件装进任意 vault 并写进 `community-plugins.json`。
- 补 `docs/实验记录/16_Obsidian插件.md`。

### 结果

面板检索 10 条 807 ms；「问这条」697 字且切题；侧栏插入追加到文末、前台插入落光标；公式渲染出 22 个 MathJax 节点。

### 原因

Web Viewer 内嵌有三条硬限制：快捷键被 Obsidian 抢、结果没法直接落进当前笔记、笔记到书库是单向的。现成插件里没有一个能承担「检索 + 提问」，只能自己做。

### 踩坑

1. 侧栏拿焦点后 `getActiveViewOfType(MarkdownView)` 返回 null，`editor.getCursor()` 停在 `{0,0}`，第一版把引用插到了 frontmatter 前面。改用 `active-leaf-change` 记 `lastMd`，再看 `hasFocus()` 决定插光标还是文末。
2. DeepTutor 用 `\(...\)` 写公式，Obsidian 只认 `$...$`，不转换就全是裸文本。加 `normalizeMath()` 转换后再渲染。
3. 忘了重启 Flask，CORS 头没生效，插件一直 `Failed to fetch`。


## 2026-12-03 夜七：会话进程，不常驻但追问更快

### 改动

- 新增 `dt_sidecar.py`：按需拉起的 DeepTutor 会话进程。一次 `import`、多轮复用，stdin 收 JSON 行、stdout 回 NDJSON；控制事件用 `{"__ailib": ...}` 区分；空闲 360 s 自退，Flask 退出时一起关。
- `app.py`：新增 `_DTWorker`（`warm` / `ask` / `close` / `ready_for`），`/api/ask_stream` 改走它，SSE 协议不变；`/api/rag_search` 返回前调 `_warm_dt_async(book)`，检索一命中就把进程拉起来；`atexit` 关进程。
- `start-ailib.ps1`：加 `AILIB_SIDECAR_IDLE`（默认 360）。
- 补 `docs/实验记录/13_接入DeepTutor.md` 13.10 一节。

### 结果

三问同一 session：首问首字 10.60 s / 12.21 s，追问 2.67 s / 4.64 s，再追问 2.76 s / 6.16 s；字数 304 → 531 → 990。对比单轮方案的追问 6.54 s / 11.4–17.8 s，首字快 2.4 倍、整轮快约 2.5 倍。限书「机器学习-周志华」首字 6.73 s，6 条来源全在该书内。sidecar 常驻实测 167 MB。

### 原因

每问一次起一个 CLI 进程，`import deeptutor` + 载入 workspace 要 1–3 s，追问等于每次重付一遍。常驻后端（8001）能解决但违背"不要常驻"，于是做成随用随起、闲着自己走的会话进程。

### 踩坑

第一版用 `run_in_executor` + `queue.Queue` 做超时读，20 s 该退却挂了 40 s。`asyncio.run` 收尾会等默认线程池里所有任务结束，而那个 `q.get()` 卡在 stdin 上永远不返回。改成 `asyncio.Queue` + 读线程 `call_soon_threadsafe`，20 s 准时退出。


## 2026-12-03 夜六：窄屏、展开全文、流式公式占位

### 改动

- `templates/rag_search.html`：新增 760px / 520px 两档媒体查询——输入框独占一行、`#askMeta` 换行、`.asktools` 左对齐换行、宽表改横向滚动。
- `templates/rag_search.html`：`.text` 底部加渐隐遮罩，`.text.open` 取消高度限制；新增 `fitText()`（判溢出）与 `toggleText()`（展开/收起）；`.blkact` 改为总是生成。
- `templates/rag_search.html`：新增 `stripMath()`，流式期间把 `$$` / `$` 公式压成 ` ▢ ` / ` ⋯ `，`end` 后再整体渲染 KaTeX。
- `templates/rag_search.html`：修 `mdLite` 的单行 `$$` 闭合——`$$...$$` 写在同一行时会吞掉后面整段 Markdown。
- `app.py`：`TEMPLATES_AUTO_RELOAD` 与 `jinja_env.auto_reload` 打开，改模板不必重启（省掉 95–115 s 预热）。
- 补 `docs/实验记录/14_本地启动与Obsidian.md` 14.8 一节。

### 结果

760 宽：10 块 / 9 个展开按钮 / 点击后块高 150→344px / 横向溢出 0。420 宽：`askBox` 377px、工具条四颗按钮一行。流式中答案正文反斜杠计数 0；`end` 后 52 个 `.katex` 节点，对偶问题的 `min` 式正常排版。

### 原因

检索页要放进 Obsidian 的 Web Viewer 里用，窗口宽度常年在 400–800px，而模板此前只有 `max-width: 920px` 一条约束。另外流式过程中 KaTeX 还没介入，窄屏下满屏都是 LaTeX 源码。

### 踩坑

`mdLite` 攒多行 `$$` 块的逻辑只认「后续某行以 `$$` 结尾」。若公式本身写成一行 `$$...$$`，开启那一行就闭合了，计数器没收到信号，于是把后面的标题和正文全塞进 `mathblk`。表现是「2. 关键观察」原样印着 `##`。修法是开启时先判一次是否同行闭合。


## 2026-12-02 夜五：与 Obsidian 双向联动

### 改动

- `app.py`：`/api/save_note` 写出的 frontmatter 增加 `source`（回书库的查询链接），正文末尾加「回到书库看这一问」。
- `templates/rag_search.html`：保存成功后出现「在 Obsidian 打开」，走 `obsidian://open?path=`；工具条加 `flex: 0 0 auto` 与 `nowrap`，`#askMeta` 截断，文件名移进按钮 `title`。
- vault 内新增 `AI问答/书库入口.md`。

### 结果

点击「在 Obsidian 打开」后 Obsidian 被唤起，窗口标题为该笔记文件名，正文一致。工具条从竖排恢复为一行。

### 原因

存笔记原本是单向的：笔记里回不到书库，书库也不知道存成了哪个文件。

### 踩坑

五颗按钮挤在一起时，`meta` 里的完整文件名把按钮压成竖排（"复 制"）。给 `.asktools` 固定宽度、按钮禁止换行、`meta` 省略号截断才恢复。


## 2026-12-02 夜四：双击启动、存笔记到 Obsidian

### 改动

- 新增 `start-ailib.ps1`（启动主逻辑）、`start-ailib.bat`（双击入口）、`start-ailib-silent.vbs`（无窗口）、`stop-ailib.bat`（按端口停止），桌面加 `个人书库.lnk`。
- `app.py`：横幅和 `webbrowser.open` 改用 `PORT`，不再写死 5000；新增 `POST /api/save_note`，把一轮问答写成 Markdown 落到 `D:\.md\AI问答\`（可用 `AILIB_OBSIDIAN_DIR` 改）。
- `templates/rag_search.html`：答案工具条加「存笔记」；`LAST` 增 `kb` / `book` 并随 localStorage 存取。
- 新增 `docs/实验记录/14_本地启动与Obsidian.md`。

### 结果

双击 `个人书库` 可用；无窗口版日志写 `logs\app.log`。存笔记两次实测：引用列表与原文路径正确；表格竖线、`$$` 多行公式、`\|x_i-x_j\|` 一字未改。

### 原因

此前只能靠终端命令启动。另有一个具体缺口：答案看完就散，落不进笔记库。

### 踩坑

cmd 按 GBK 解析 `.bat`，UTF-8 中文把 `echo` 行切断，后半截当命令执行。改 `.bat` 纯 ASCII 转发 + `.ps1` 带 BOM 存正文。另 `powershell` 不在当前 PATH，`.bat` 改用 `%SystemRoot%` 绝对路径。


## 2026-12-02 夜三：页内交互补齐（单块提问 / 引用回跳 / 复制重答 / 刷新恢复）

### 改动

- `app.py`：`_slim_sources()` 增加 `id`（块 id），`/api/ask` 与 `/api/ask_stream` 的引用都能回到具体块。
- `templates/rag_search.html`：
  - 每条命中块的正文下挂「就这条问 DeepTutor」，只带 70 字引文并限定 300 字，避免长引文触发多轮检索（87 s → 16.6 s）。
  - 块加 `id="blk_<块id>"` 与 `data-book` / `data-page`；引用 chip 可点击，先按块 id 找，找不到按「书名 + 页码」兜底，命中后高亮 1.8 s。
  - 答案头部加 `复制`（`navigator.clipboard`，失败退回 `execCommand`）与 `重答`。
  - 每次问答写入 `localStorage`（`ailib_last_ask_v1`），页面 ready 后恢复上次答案，meta 标「上次 HH:MM」，追问的 session 一并恢复。
  - 换检索时清空 `BLK` / `HASPAGE`，避免旧 id 残留。
- `13_接入DeepTutor.md` 新增 13.9 节；新增截图 `figs/UI_DeepTutor交互_引用跳转.png`。

### 结果

单块提问 16.6 s / 318 字；引用点击后 `.text.flash` 计数 1、背景变 `rgb(253, 246, 227)`，1.8 s 后自动消失；刷新后 `askBox` 自动恢复，meta 显示「… · 上次 20:57」，正文 4,391 字、引用 8 条。

### 原因

能问整批，但问不了"就这一条"；引用只是文字，点不动；刷一下页面 25 秒的答案就没了。这三件事都直接影响"检索完接着读下去"这个动作。

### 踩坑

分组容器与组内第一块用了同一个 `id`，`getElementById` 拿到容器，`flash` 加在 `.hit` 上，`.text.flash` 恒为 0。改成块用 `blk_` 前缀。


## 2026-12-02 深夜二：解答改成流式，支持追问

### 改动

- `app.py` 新增 `POST /api/ask_stream`：`Popen` 逐行读 DeepTutor 的 NDJSON，把 `content`（`trace_kind=llm_chunk`，模型文本增量）转成 SSE，`sources` / `sid` / `stage` 各有独立事件，`end` 用 `result` 的整段答案校正后再渲染。`Response(stream_with_context(...), mimetype="text/event-stream")`，断开时 `GeneratorExit` 释放锁，超 300 s 主动 kill。
- 抽出 `_ask_argv()` 与 `_slim_sources()`，`/api/ask` 与 `/api/ask_stream` 共用；`/api/ask` 补 `session` 入参与返回，作为流式不可用时的降级入口。
- `templates/rag_search.html`：`runAsk()` 用 `fetch` + `ReadableStream` 消费 SSE，每 70 ms 重渲染一次并带闪烁光标，结束统一渲染 KaTeX；答案区底部加追问输入框，复用 `ASID`（`--session`），主按钮始终新开会话。
- `mdLite()` 支持 `--` 打头的列表项（LLM 常用两个连字符当项目符号）。
- 新增截图 `figs/UI_DeepTutor流式_答案.png`、`figs/UI_DeepTutor流式_追问.png`；`13_接入DeepTutor.md` 新增 13.8 两节。

### 结果

全库问核技巧：首字 12.85 s、26.3 s 完成、1,229 个增量、2,814 字、52 处 KaTeX。追问「和多项式核比什么时候用高斯核」：首字 6.54 s、11.4–17.8 s 完成，同一 session 且答案开头写明"上一轮已经回答过了"，给出两核对照表。会话 id 在 2.1–4.9 s 就先到，早于检索进度。

### 原因

之前整段生成完才返回，20 多秒里页面只有一行"正在咨询"。CLI 本身已经在吐 token（1,577 行事件里 1,538 行是增量），中间转发一层就能逐字出；顺手把 `--session` 接上，追问不用重复问题。


## 2026-12-02 深夜：DeepTutor 嵌回书库检索页

### 改动

- `app.py` 新增 `POST /api/ask`：起 DeepTutor 的 CLI 单轮进程（`python -m deeptutor_cli run chat <q> --kb <kb> --language zh --format json`），解析逐行 JSON 事件流，取 `result` 的答案与 `sources` 的引用。全程 `_ask_lock` 串行，超时 300 s。
- 限书不再用 `--config book=`（pydantic 严格校验，未声明的键直接报 `Extra inputs are not permitted`），改为改写 `kb_config.json` 里固定条目 `ai-library-限书` 的 `book` 字段，再用 `--kb ai-library-限书` 起进程。固定复用同一个 KB 名，不每本书新建库。
- `templates/rag_search.html` 结果列表上方加 `#askBar`（实心按钮「让 DeepTutor 解读这几条」），下方 `#askBox`（标签、耗时与 KB 名、收起、正文、引用 chip）。新增 `mdLite()` 轻量 Markdown 渲染、KaTeX 公式渲染（CDN，失败降级）、表格切列避开公式内 `|`、引用 chip 去重与脏 chapter 过滤、换检索即收旧答案。
- `docs/实验记录/13_接入DeepTutor.md` 改标题为「书库检索与 DeepTutor 的双向接入」，新增 13.7 全节（方向、链路、`/api/ask`、前端、实测、边界），13.5 第 1 条按 workspace 修复后的实际状态改写。
- 新增截图 `figs/UI_DeepTutor解读_按钮.png`、`figs/UI_DeepTutor解读_答案.png`。

### 结果

检索页内点一次按钮即可就地提问。实测：全库「支持向量机的核技巧是什么」20.4–25.6 s、答案 2,689–4,136 字、引用 8 条；限「机器学习-周志华-书签带目录」问对偶问题推导 28.4 s，12 条来源全部落在该书。LaTeX 公式与核函数表渲染正常。

### 原因

上一版把 ai-library 做成了 DeepTutor 里的一个指针，入口搬到对方界面。方向错了：索引和界面本该留在书库侧，DeepTutor 只补"读完之后能问"这一层。


## 2026-12-02 夜：书库检索接进 DeepTutor

### 改动

- DeepTutor（pip 安装的 site-packages）新增 `ai_library` RAG provider：`services/rag/pipelines/ai_library/pipeline.py` 把检索转发到 `POST http://127.0.0.1:5077/api/rag_search`，不动本地索引。
- `factory.py` / `kb_types.py` / `manager.py` / `api/routers/knowledge.py` 各加一处注册点，KB 走"连接指针"路径（跳过建索引、孤块清理、embedding 对齐）。
- 新增 `docs/实验记录/13_接入DeepTutor.md`、`figs/UI_DeepTutor知识库.png`、`figs/UI_DeepTutor首页.png`。

### 结果

注册两个指针 `ai-library-全库`、`ai-library-机器学习`（后者绑定周志华《机器学习》）。`deeptutor kb search ai-library-全库 "梯度下降 学习率"` 命中我们书库的块，延迟 776–864 ms；Knowledge Center 三个库并列显示，两个指针带 `Ai_library` 标签。

### 原因

DeepTutor 自带 llamaindex 会重新切块、重新 embedding，等于把 6,608 份 PDF 再索引一遍，E8–E11 的数据层成果全作废。它本来就有 `lightrag-server` / `ima` / `weknora` / `kiwix` 这类外部指针的先例，照此加 provider 是改动面最小、所有权最清晰的接法。


## 2026-12-02 深夜：版本标注与选书入口落到界面

### 改动

- `rag/bm25_index.py`、`rag/search.py`：检索链路贯通 `only_book`，BM25 与 dense 都在过滤后取候选，而不是先取全库再筛。
- `app.py`：加载 `data/book_versions.json`；新增 `GET /api/rag_books` 返回 292 本可选书（书名 / 分类 / 块数 / 章数）；`/api/rag_search` 接受 `book` 参数，每条结果附带同组其他书名。
- `templates/rag_search.html`：加选书输入 + datalist + 清除；结果按"书 + 章"合并，章标题取 meta 原文并过滤脏章节；版本信息以"另有 N 个版本 ▾"展开；`?q=` 直接检索。
- 新增 `figs/UI_检索页_选书与版本.png`、`figs/UI_检索页_结果.png`。

### 结果

限书检索 `快速排序` 在 hello-algo-java 上 8 条全部来自该书，top-1 命中 11.4.1 算法流程（p.228）；全库 `支持向量机 核技巧` 返回 4 本不同书，其中周志华两份副本互标版本。10 条结果耗时约 4.3–4.9 秒（含重排）。

### 原因

E11 的结论是"识别保留、折叠回退、版本信息放展示层"，界面是这条结论的落点。选书入口同时校正目录浏览与检索之间的落差——用户知道要哪本书时，不该让别书的块混进候选池。


## 2026-12-02 夜：版本组识别与结果折叠的负结果

### 改动

- 新增 `rag/book_near_dup.py`：词级 Jaccard 扫"书名不同、正文重合"的书对，产物 `data/book_near_dup.json`。
- 新增 `rag/book_versions.py`：书级向量均值余弦聚类（cos ≥ 0.98 且块数比 ≤ 4），产物 `data/book_versions.json`，7 组 24 本。
- 新增 `rag/evaluate_versions.py`：三配置对比（不限制 / 每书 ≤ 2 / 每组 ≤ 1），产物 `data/eval_v3_versions.json`。
- `rag/search.py`：`_finish()` 支持按版本组折叠，`collapse_versions` 默认关闭。
- 新增 `docs/实验记录/12_版本组与结果折叠.md` 与 `figs/E11_版本组折叠与多样性.png`。

### 结果

识别可用（7 组、24 本，逐组确认为多副本 / 多版次 / 多语言版本，无误报）；折叠不可用：group1 相对 stack 掉 23.09 点 R@10、8.55 MRR、10.31 nDCG；只做"每书 ≤ 2 条"也掉 12.27 点 R@10。多样性 3.52 → 8.07。

### 原因

v3 集的 `gold_chunks` 允许同章相邻块都算相关，一本书占 top-10 的 3–4 条本来就是"对的"。限量把 gold 挤出前 10，指标必掉。版本信息应放展示层，不进排序层。


## 2026-12-02 傍晚：检索入口与评测管线对齐

### 改动

- 新增 `rag/bm25_index.py`：生产侧 BM25 倒排（jieba + crc32 + k1=1.2 / b=0.75，与 `rag/bm25_eval.py` 同口径）。首次构建 785,854 个词项，缓存到 `data/index_v2/bm25_post.pkl`，之后加载 2 秒。
- `rag/search.py`：`Searcher(..., load_bm25=False)`；`search(..., mode="hybrid", qtext=...)`，两路各取 200 候选、min-max 归一、0.6 : 0.4 加权后取 top-k。
- `app.py`：`Searcher(..., load_bm25=True)`；`/api/rag_search` 从 `mode="sparse"` 改为 `mode="hybrid"`。

### 原因

评测用的是「BM25 + dense 6:4 + 重排 + 去重」，而入口一直是纯学习型稀疏单路。两者不是一套东西，报告里的 .5933 在应用里跑不出来。这一轮把入口对齐。

### 验证

- `py_compile` 通过；`Searcher(load_bm25=True)` 加载 21 秒（含 dense.npy 与 faiss）。
- 12 条 v3 query 抽样：top-1 命中正确书 9 条，R@10 8/12。前 12 条都是 chapter 类，样本有偏，只用于验证管线能跑通，不作指标引用。
- 单条混合召回 0.2–0.6 秒。

---


## 2026-12-02 下午：项目报告收口

### 新增

- `5.16 真实感评测集上的七条算法路线`：七条路线的判决表（判据、实测、裁决）、数据层去重（E8/E9/E10）、最终管线、方法论收获。
- `8.4 语料层的重复入库`：症状、为什么肉眼发现不了、两处根因、修复方式、遗留（近重复未测）、教训。
- `11.5 结构感知：写进前缀有用，当成检索层级有害`。
- `11.6 先去重，再调参：一条不在算法层的结论`。
- 原 11.5/11.6 顺延为 11.7/11.8。

### 修订

- `5.13` 加「（7）本节结论的适用边界」：130 条自动构造 query 上的结论不能外推到语义检索。
- `5.14` 加「（4）一年后回看：原生结构两级只对了一半」。
- `8.3` 补 v3 集自身四条局限与"三指标一起报"的约定。
- 摘要补一段：七条算法路线全负、唯一正向在数据层。
- 附录 A 的口播数字换成 v3 集与最终配置；附录 B 补 20 条检索实验复现命令。

### 数字核对

报告里每个指标都对着 `data/*.json` 复核过一遍，改掉四处：

1. dense 单路基线从凭记忆写的 .2157 改为 .4770（v3 集真实值），并据此重写「九配置」表全部九行。
2. 跨语言子类差值从 35.3 点改为 36.6 点（dense .5026 对 BM25 .1367）。
3. E8 随机删书对照的 MRR 增益从 1.8 改为 1.11（.6358 对 .6247），nDCG 为 0.82。
4. 4:6 与 6:4 的 R@10 差值从 1.4 点改为 0.39 点（.5101 对 .5140）。

### 顺带修正

E5 那一行的口径补全：重排前 R@10 峰在 w=0.40（.5140）、MRR/nDCG 峰在 w=0.80（.5384/.5673）；重排后 w=0.60–0.80 的 R@10 都停在 .5581，只有 MRR 在爬到 .6356；union 与 w=0.40 逐位相同。

---

## 2026-12-02 上午：E9 补充分析（归因修正）

### 三类贡献

拆开测块级去重的三个来源（都叠加在书目去重之上）：

| 配置 | 块数 | R@10 | MRR | nDCG | ΔR | ΔMRR |
|---|---|---|---|---|---|---|
| 只做书目去重 | — | .5798 | .6757 | .7007 | — | — |
| + 单书内部 | 5,629 | .5909 | .6812 | .7077 | +1.11 | +0.55 |
| + 同一系列 | 1,796 | .5822 | .6967 | .7200 | +0.24 | **+2.10** |
| + 真跨书 | 1,350 | .5798 | .6868 | .7089 | 0.00 | +1.11 |
| 三类全上 | 8,775 | .5933 | .7133 | .7352 | +1.35 | +3.76 |

三类单独相加与全上完全一致（1.35 / 3.76 / 3.45），互不重叠。

两类重复修的是不同指标：inner 删噪声块让出 top-10 名额，抬 R@10 但不动 MRR；series 与 cross 删"同段落的其他副本"，剩下的唯一副本排到第一，抬 MRR 但不动 R@10。

### 归因修正（E9 写错了）

E9 把 inner 写成"页眉版权水印、目录页与正文重复"。抽样取证后不成立：

- 5,611 组里 5,604 组是 2 块组，正文长度中位数 512 字，是正常块长度。
- 96% 的两块 `page_start` 完全相同。
- 规则扩展上界（同书内 30–80 字、前 20 字相同的组）只有 101 块，页眉类在语料里几乎不存在。

真实成因是**同名书被解析两次入库**。68 本书的 id 分成两个大于 2,000 的间隔，两段块数完全相等：

| 书 | 第一段 | 第二段 |
|---|---|---|
| 世界图景的机械化 | 1,258 块 | 1,258 块 |
| Agentic-Design-Patterns-CN | 879 块 | 879 块 |
| agentic-design-patterns-zh | 501 块 | 501 块 |

合计 11,464 块，占保留书 6.8%。两段完全相等说明没有内容差异，不存在漏掉的近重复。

### 为什么 E8 漏掉

E8 的判定是"按 `book` 分组，每本书取首尾各 3 块做指纹"。同名书的所有块归到同一条目，指纹自己跟自己比，永远检测不到重复。E8 只能抓"书名不同但内容相同"，那正是两套文件名清洗规则造成的。

E9 的块级 md5 当时是为了抓跨书转载，结果顺带把同名书的两段副本也抓了。这是为什么 inner 占了块级去重的 64%。

### 对 E8 的影响

E8 单独评测的 +1.79 偏低——当时索引里还有 11,464 块同名重复没清。E9 叠加后已补上，最终配置（.5933 / .7133 / .7352）不受影响。

### 结论

块级完全重复这条线走到边界：8,775 块 / 2.88%，已清完。继续往下只有两条路——近重复（MinHash，工程量高一个数量级，收益未知），或转产品化与报告收口。

### 新增

- `rag/evaluate_dedup_category.py`、`rag/inner_struct.py`、`rag/inner_reclass.py`、`rag/split_books.py`
- `docs/实验记录/11_去重分类拆解.md`、`figs/E10_三类贡献与同名重复.png`

---

## 2026-12-01 深夜：E9 块级去重（叠加后总增益 R@10 +3.14）

### 问题

E8 清掉 84 本重复书，但只处理了"整本书被解析两次"。块级重复没查。

首版统计得 41,447 个冗余块（占 12.29%），这个数字是错的——它把 E8 已经删掉的 32,715 块也算了进去，那批块与保留书逐字相同，凭空造出大量"跨书重复"。剔除 84 本后重算，真实规模 **8,775 块 / 304,607 块 = 2.88%**。

### 结构

| 类别 | 组 | 冗余块 | 内容 |
|---|---|---|---|
| 单书内部 | 5,611 | 5,621 | 扫描版每页版权水印、赛题论文目录页与正文重复、图表标题 |
| 同一系列 | 608 | 1,796 | hello-algo 11 个语言版本的前言、致谢、章节说明 |
| 真跨书 | 972 | 1,350 | AI 机理五册合订本与各单册、赛题论文与评析文章 |
| 论文 | 8 | 8 | 同篇论文两次入库 |

### 结果

单独评测：

| 配置 | R@10 | MRR | nDCG |
|---|---|---|---|
| base_rerank | .5619 | .6247 | .6555 |
| chunk_dedup_rerank | **.5853** | .6340 | .6703 |
| ctrl_rerank（随机删 8,770） | .5637 | .6257 | .6562 |

净效应 **+2.16 / +0.83 / +1.41**：R@10 过 +1.5 判据，MRR 与 nDCG 未过，判部分采纳。

叠加（书目 + 块级）：

| 配置 | R@10 | MRR | nDCG |
|---|---|---|---|
| base_rerank | .5619 | .6247 | .6555 |
| **stack_rerank** | **.5933** | **.7133** | **.7352** |
| stack_ctrl_rerank | .5816 | .6766 | .7013 |

相对 base **+3.14 / +8.86 / +7.97**，相对"书目+随机块"对照 +1.17 / +3.67 / +3.39。三段增益全部正向，采纳。

### 机制

为什么删 2.88% 的块，R@10 比删 9.7% 的书涨得还多：

- 书目去重删的是"整本书的第二份"，块向量与第一份完全相同，删掉主要改善排序——所以 E8 的 MRR 涨 3.99、R@10 只涨 1.79。
- 块级去重删的是"同一段落的多份副本"，BM25 词频与 dense 向量几乎一致，一次检索会命中同一段落 3–4 次。删掉后 top-10 能塞进更多不同内容，但排第一的没变——所以 R@10 涨 2.16、MRR 只涨 0.83。

实例：查询"hello-algo 那本图解数据结构里讲栈的部分"，未过滤时 top-20 里有 **16 条**是 11 个语言版本的同一段话。

### 新增

- `rag/chunk_dedup.py`：全库块级完全重复统计
- `rag/chunk_dedup_detail.py`：剔除 84 本后的分类统计与 gold 冲突检查
- `rag/evaluate_chunkdedup.py`：块级单独评测 + 随机块对照
- `rag/evaluate_dedup_stack.py`：两级叠加评测，同时生成 `data/dedup_manifest.json`
- `docs/实验记录/10_块级去重.md`、`figs/E9_块级去重与叠加.png`

### 落地

`data/dedup_manifest.json` 存两张表（`drop_books` 84 本 + `drop_chunks` 8,775 块），`Searcher` 读取后同时过滤，`app.py` 已开启。候选取回量从 `k*2` 调到 `k*10`——hello-algo 那条 query 在 `k*2` 下只能召回 17 条。

保留方规则改为"组内有 gold 就保 gold，否则保最小 id"，组内只留一块，保证评测删的和产品删的是同一批。

---

## 2026-12-01 深夜：E8 书目去重（七条路线后第一条正向）

### 问题

核查 meta 时发现 `type=book` 的书只有 **376 本**，不是之前认知的 905 本。同一份 PDF 被两套书名清洗规则各解析了一次，两个 book 名各占一份块。已有证据：`1952-2026高考历年数学真题答案 (未知) (z-library...)` 与 `...-未知` 各 10,249 块，逐字相同。

### 判定

按内容指纹判定：块数 + 前 3 块正文 md5 + 后 3 块正文 md5，三项全同判为重复。哈希前先剥掉块文本的 `[书] 书名 ` 前缀，否则书名写法不同会全部漏判。保留方按优先级定：评测集引用 > 块数多 > 入库早。

结果：**82 组重复、84 本书、32,715 块，占全库 9.70%**。评测集 gold 落在被删书里的条数为 0。

### 结果

四配置：

| 配置 | R@10 | MRR | nDCG |
|---|---|---|---|
| base | .5140 | .3794 | .4790 |
| dedup | .5265 | .4226 | .5165 |
| base_rerank | .5619 | .6247 | .6555 |
| dedup_rerank | **.5798** | **.6757** | **.7007** |

对照实验排除了"语料变小所以变好"的解释：随机删 72 本、32,935 块（规模误差 0.7%），R@10 与 base **逐位相同**（.5140 / .5619），只涨 MRR 1.8。去重净效应（真去重减随机删）重排后 **+1.79 / +3.99 / +3.70**。

分类型看 chapter 类受益最大（MRR +10.28）；paper_topic 三项全零——改动只作用于书，论文侧未动，可作天然对照。

### 新增

- `rag/book_dedup.py`：指纹识别 + 保留方判定 + gold 冲突检查
- `rag/evaluate_dedup.py`：四配置对照
- `rag/evaluate_dedup_ctrl.py`：随机删对照组
- `data/book_dedup.json`：keep_map 与 82 组明细
- `docs/实验记录/09_书目去重.md`、`figs/E8_书目去重对照.png`

### 落地

不重建索引，在候选生成阶段过滤（`keep_map` 84 项字典查）。保留原索引与块 id，评测集不需重做，规则可随时回退。

---

## 2026-12-01 夜：E5 融合权重上界

### 实验（E5 意图路由，判无价值）

- 90 条 query × 17 个权重扫描，同时算 R@10 / MRR / nDCG。首版脚本踩了 `argmax` 平局的坑——R@10 取值离散，61/90 条 query 被判最优 w=0.10，全是假象；补上 MRR/nDCG 后正常。
- 四条汇总：oracle 上界 +3.06/+2.88/+4.21；subtype 三参数 +0.28/+1.12/+1.48；留一法全负 −0.56/−0.56/−1.07。权重敏感 query 只有 37/90（R@10 口径）。
- 判无价值：可实现增益不到 1.5 点，留一法为负说明全局最优本身是 90 条上的过拟合产物。

### 实验（E5b 权重修正，微增益不采纳）

- 重排候选换成 0.60 / 0.70 / 0.80 / 并集四路，口径与 E1 一致。w=0.80 的 MRR .6356、nDCG .6612，比 E1 的 6:4 高 1.09 / 0.57 点，但 R@10 降 0.38。
- 并集路与 E1 原配置逐位相同，说明 w=0.80 没带来新金标，只增噪声。

### 发现（两条，写进报告）

- **指标口径分裂**：R@10 峰在 w=0.40（BM25 主），MRR/nDCG 峰在 w=0.80（dense 主），MRR 口径相差 15.9 点。根因是 BM25 的 `1/(j+1)` 归一后 top1 恒为 1.0，权重 0.6 时压过 dense 的 0.4。R@10 奖励"金标塞进前 10 但排后面"。E1 的"6:4 最优"必须加口径限定。
- **召回天花板**：四种候选重排前 MRR 差 15.9 点，重排后全部收敛到 .6247–.6356；R@10 全部收敛到 .5581–.5619。重排是排序修复器，不创造召回。跨库 R@10 在 .56 封顶，由此给方案 A 的依据。

### 新增

- `rag/evaluate_oracle_weight.py`、`rag/evaluate_rerank_weight.py`、`docs/实验记录/07_E5融合权重上界.md`、`data/eval_v3_oracle.json`、`data/eval_v3_rerank_weight.json`、`figs/E5_权重与指标分裂.png`。

## 2026-12-01 夜：E2 与 E3

### 实验（E3 MarginMSE 蒸馏，失败）

- 训练数据从 v2 的 130 条构造，有效 88 条（content 只留 11/30——19 条的 gold 块连 dense top-100 都进不去）。教师 margin 中位 0.978。
- LoRA r=16，352 步，170 秒，loss 从 0.083 收敛到 0.0004（严重过拟合）。
- 9 本 gold 书 12,407 块上书内验证：原 bge-m3 R@10 .484 → 蒸馏后 .157，**−32.8 点**，MRR −47.5。
- H6 推翻。归因：训练 query 词面泄漏把模型教成"字面匹配器"、88 条样本撑不住 16 epoch、教师 0~1 概率与学生 cosine 的尺度差导致向量二值化。
- 回退，不接入检索。四条优化方案入档，推荐转 E4 重排器微调（不改块向量、无需重编码）。

### 实验（E2 自动书名识别，失败回退）

- 规则片段 10%、交叉编码器 33.3%（归一化口径）、清洗候选池后 10%，判据 80% 未达。
- 归因：候选池混入作业文档；bge-reranker 是相关性模型不是实体匹配器；口语简称与正式书名的鸿沟。
- 回退：放弃自动识别，改检索页显式选书。`.616` 定位为"用户已指定书"指标。

### 新增

- `rag/book_router_v2.py`、`rag/build_margin_data.py`、`rag/distill_margin.py`、`rag/evaluate_margin.py`。
- `docs/实验记录/05_E3蒸馏失败.md`、`data/eval_v3_margin.json`、`data/train_margin_v2.jsonl`。

## 2026-12-01 夜：E0 复盘与 E2

### 实验（E0 复盘）

- 六个设计缺陷入档：paper_topic 20 条全为"中问英"、每格 10 条权重过大、gold 只取单块或同章 2–4 块、原数据 gold 有重复 id、改写由同一人读过 gold 后完成、旧新口径混用。
- 按 subtype 拆开单路 R@10 后发现：dense 在口语化 .562、跨语言 .503 领先，但在同义改写 .367 输给 BM25 .408。术语密集的问法保留专业词，词法命中仍占优。这条撤销了"换真实问法稠密全面胜出"的笼统说法，E5 意图路由从可选变必需。

### 实验（E2 章级两级检索）

- 章级结构统计：10,589 个 (book, chapter)，只覆盖 298 本书（905 本的 1/3），另有 42,303 个无章名的书籍块。
- 章名质量：930 个纯编号（8.8%），部分被截成正文片段（如 `11.3.8 因为有了这个引理…`）。
- 全库两级（章级 top5 → 章内块）：chapter R@10 **.100**，比平铺 .448 掉 34.8 点。归因：金标章进章级 top5 只有 3/30，14 条根本不在 top200。
- 书内两级：R@10 .185，同样负向。重排把 .189 拉到 .185，说明重排不能修复召回缺失。
- 书名路由（oracle）：书内平铺融合 .543、重排 **.616**，比全库最优高 16.8 点。重排深度消融显示全库 top50→200 只涨 3.6 点，收益来自书名约束本身。
- 自动书名识别（规则版）top1 仅 3/30 = 10%，不可用，转 E5。
- 章级作为重排上下文：单块 .616 → 拼接前后块 .604（100 字窗口）/ .608（60 字窗口），两版都降，否决。
- 结论：H5 推翻。结构先验的有效位置是"书名→书"，不是"书→章"；章级降为展示分组与重排上下文。重排上下文实测也不成立，最终只剩展示与引用。

### 新增

- `rag/build_chapter_index.py`（章级索引）、`rag/evaluate_hier.py`（全库两级）、`rag/evaluate_bookroute.py`（书名路由对照）、`rag/book_router.py`（规则版书名识别）。
- `data/index_v3/`（9,657 条章级向量）、`data/eval_v3_hier.json`、`data/eval_v3_bookroute.json`、`data/eval_rerank_depth.json`、`data/eval_book_router.json`。
- `docs/实验记录/03_E0复盘与优化.md`、`docs/实验记录/04_E2章级两级检索.md`、`figs/E2_层级检索对比.png`。

## 2026-12-01

### 新增

- 三盘整合书库：C / D / Z 三盘电子书去重合并到 `D:\path\to\project\语料库\书库`，6,608 个文件、54.9 GB、11 个分类；发现 `Z:\团队空间\g&z` 与 `D:\01-资料\library\gezi` 是同一批文件的镜像（675 组重复、30 GB），已去重。
- `rag/build_index_v2.py`、`rag/eval_set_v2.py`、`rag/evaluate_v2.py`、`rag/evaluate_v2_adv.py`、`rag/patch_meta_cat.py`。
- `data/index_v2/`：337,322 块统一索引（书籍 202,439 + 论文 134,883），五类块编码用时 4,872 秒。
- 应用接入：`GET /rag` 检索页，配套 `POST /api/rag_search`、`POST /api/rag_warmup`、`GET /api/rag_status`；首次访问懒加载索引（约 1–2 分钟，页面有进度提示）。
- `templates/rag_search.html`。

### 实验（v2 全量语料）

- 基线（130 条 query，五类）：dense avg R@10 0.543、sparse 0.708、RRF 1:2 0.597。
- 改进：`sparse top-50 → bge-reranker-v2-m3 → top-10`，avg R@10 0.733；内容型 0.600→0.667、话题型 0.345→0.445、话题型 nDCG 0.691→0.874。
- 章节型 dense 从旧语料 0.103 升到 0.367，验证"书名 > 章名"逐块前置修复了分块短板。
- RRF 在 33.7 万块规模上失效：稀疏权重加到 1:8 仍只有 0.626，低于单路 0.708。
- 重排作用方向与旧语料相反：12.8 万块时洗坏内容型，33.7 万块时抬升内容型，说明重排的价值由候选池的脏度决定。

### 实验（BM25 对照，E1）

- `rag/bm25_eval.py` 自实现 BM25：jieba 分词 + 倒排 + k1=1.2 / b=0.75 + 停用词表 + crc32 确定性 token id，8 进程分词 113 秒，785,854 词项，avgdl 337.6。
- BM25 单路 avg R@10 0.827，比 bge-m3 学习型稀疏 0.708 高 11.9 点，比 v2 最优管线（sparse top-50 + 重排）0.733 高 9.4 点。
- `rag/evaluate_bm25_adv.py`：BM25 + dense 分数融合 α=0.1/0.2/0.35 全部降分（0.819 / 0.812 / 0.808）；BM25 top-50 + 重排 0.808，也降分。
- 结论：本语料的稀疏优势来自 jieba 词边界与词频/长度归一，不来自学习型稀疏；评测集偏"词面可解"（content 抽词、chapter 章名、book 书名），BM25 已接近上限，因此评测集改造（E0）升为第一优先。

### 文档

- `docs/优化方案_v3.md`：短板诊断、六个创新点、深度学习算法对齐表、E0–E6 实验矩阵、完整性与可行性。
- `docs/优化方案_v4.md`：检索 arXiv 与开源 RAG 项目后的四条修正（原生结构两级检索、MarginMSE 蒸馏、Late Chunking 对照、多向量可行性上调）。

### 变更

- `rag/config.py` 增加 `INDEX_V2`、`LIBRARY`。
- `data/index_v2/meta.jsonl` 回填 `cat`：书籍 202,439 条全部命中，论文 134,733 条命中（余 150 条无摘要块可对）。
- `docs/项目报告.md` 新增 5.13；`docs/检索实验v2记录.md` 第 5 节填入指标。
- 新增 `data/corpus/chunk_texts.pkl`（531 MB，id → 块文本，供检索页展示结果片段）。

## 2026-11-30

### 新增

- `paths.py`：数据根目录统一解析。本地用 `./data`，云端读 `AILIB_DATA`，打包后仍指向 exe 同目录。
- `Dockerfile`、`.dockerignore`、`render.yaml`、`requirements-deploy.txt`：容器与 Render 部署配置。
- `docs/部署说明.md`：三条部署路线、环境变量、线上限制、数据上云的两种办法。

### 变更

- `app.py`：端口读 `PORT`（默认 5000）、监听地址读 `AILIB_HOST`；新增 `AILIB_PASSWORD` HTTP Basic 认证，不设环境变量则不启用，本地行为不变。
- `db.py`、`books.py`、`links.py`、`fanqie.py`、`agent.py`：数据路径改从 `paths.DATA_ROOT` 取，不再各自拼 `data`。
- `README.md`：目录树补新增文件，「推送到 GitHub」改为已推送状态，加「部署成在线站点」一节。

### 验证

- 七个改动模块 `py_compile` 通过；`selfcheck.py` 25 项全过，库仍 519 条；启动后首页 HTTP 200、525,905 字节。
- 仓库已推送到 `https://github.com/zrx-11/ai-library`，`main` 分支。

### 深度学习检索实验（课程部分，独立于主程序）

- 新增 `rag/` 包：`config.py`（路径与参数）、`embedder.py`（bge-m3 三表征，不依赖 FlagEmbedding）、`build_index.py`（FAISS + 稀疏倒排）、`search.py`（dense/sparse/RRF/单书降权）、`finetune.py`（弱监督 LoRA）、`rerank.py`（交叉编码器）、`eval_set.py`、`evaluate.py`、`evaluate_rerank.py`、`evaluate_lora.py`。
- 语料：`D:\library\新建文件夹` 四卷 413 本、10.4 GB；395 本 PDF 中 267 本有文本层，中文可用 214 本、85,788 页；抽出 83,888 页、5,960 万字，切成 128,556 块（章节感知 + 512 字滑窗）。
- 索引产物（`data/index/`）：`dense.faiss` 502 MB、`lexical.pkl` 319 MB、`meta.jsonl` 20 MB。
- 评测：90 条 query（书名/章节/内容各 30）；基线 dense 0.605、sparse 0.628、RRF 0.623–0.626；加 bge-reranker-v2-m3 重排后 RRF 配置章节型召回 0.103→0.185。
- 微调：弱监督 3,313 对（书名/章节标题/相邻块），LoRA r=16、552 步、显存 3.82 GB；重编码后稠密路细粒度退化（内容型 0.933→0.367），稀疏路保持 1.000。保守消融（lr=1e-4、150 步）书名型召回 0.767→0.833、内容型恢复至 1.000、章节型仍 0.175，说明退化来自训练强度而非信号本身。
- 模型权重：`models/bge-m3`（2.27 GB）、`models/bge-reranker-v2-m3`（2.27 GB）、`models/bge-m3-lora`（9.2 MB）、`models/bge-m3-lora-soft`（9.2 MB）。
- `docs/项目报告.md` 新增 5.10–5.12，并在第五章开头改掉"没有训练任何模型"的旧表述。

### 环境变更

- torch 从 2.14.1+cpu 换成 2.9.1+cu128（阿里云镜像下载轮子），CUDA 12.8 可用，RTX 5060 Laptop 8 GB。
- 卸载 torchvision 0.29.1：它与 torch 版本不匹配，导入直接报 `operator torchvision::nms does not exist`，导致 transformers 无法加载 XLMRoberta。
- 新增依赖：faiss-cpu、datasets、peft、accelerate、jieba、rank_bm25。


## 2026-11-26

### 新增

- `docs/项目说明.md`：项目定位、七个模块、数据模型、技术选型、能力边界。
- `docs/项目流程.md`：安装启动顺序、三类内容入库链路、阅读与 Agent 流程、开发验证流程。
- `docs/交付说明.md`：交付清单、环境要求、实跑验证结果、隐私说明、未完成项。
- `docs/文档索引.md`：八份文档的分工与三条阅读路线。
- `CHANGELOG.md`：本文件。
- `install.bat`：首次安装，找 python、建 venv、装依赖、跑自检，可选装 OCR 与向量检索。
- `selfcheck.py`：纯标准库的环境自检，25 项检查，返回码 0/1。

### 变更

- `README.md` 重写：补架构图与文档索引，数据口径按实际库统计改写，清掉面向评审的说法。
- `start.bat` 增加 5000 端口占用检测，探测改用 venv 内的 python，不依赖系统命令。
- 全项目初始化 git 仓库，首次提交。

## 2026-11

### 新增

- `docs/graph/`：架构总览、力导向图、折叠树、原始图数据，236 节点 503 边。
- `docs/_build/_verify.py`：反向比对报告第十章代码块与源文件。
- `DEEPTUTOR_SETUP.md`：DeepTutor 独立安装与对接。

### 变更

- 放弃 exe 分发。双击 exe 仍然是浏览器界面，还会多弹一个黑窗口，改用 `start.bat`。
- `app.py` 打开浏览器的条件从「仅打包后」扩展为「打包后或设了 `AILIB_OPEN_BROWSER=1`」。
- 报告第十一章重写为「新意来自课程之后的判断」，去掉评分导向的表述。

### 修复

- `start.bat` 原来用 powershell 延时开浏览器，会阻塞三秒且浏览器先于服务弹出。改为由 `app.py` 的定时器负责，启动脚本只设环境变量。

## 2026-11 上旬

### 首次建成

- 九个业务模块：`app.py`、`db.py`、`books.py`、`links.py`、`weread.py`、`fanqie.py`、`problems.py`、`agent.py`、`agent_dt.py`，共 2,460 行。
- 前端两套模板：`index.html`、`reader.html`，共 1,631 行。
- 37 个路由，六种书格式、链接分层存档、微信读书网关、番茄目录、题目 OCR、两级检索 Agent。
- `items` 单表统一数据模型，`settings` 存本机配置。
