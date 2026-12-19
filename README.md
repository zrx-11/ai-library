# 📚 个人书库 · AI-Library

> 一个跑在本机的个人书库 Web 应用。本地电子书在线阅读、全网链接收藏归档、微信读书书架同步、番茄小说目录、题目 OCR、内嵌 Agent，都在同一个界面里。
> 课程：人工智能导论 课程作业。做法是复用开源库、借鉴开源项目设计，自己写把它们串起来的那一层。

---

## 这个库现在装着什么

| 项 | 数量 |
|---|---|
| 条目总数 | 519 |
| 本地书 | 30（PDF 25、DOCX 2、TXT 1、CBZ 1、XLSX 1） |
| 链接收藏 | 487（只存卡片 480，正文存档 8，另有 1 条笔记） |
| 题目 | 1 |
| 微信读书远端书架 | 476 本（按需同步，未全部入库） |
| 分类 | 1 |

`items` 的 519 条是本地库里的全部记录，微信读书的 476 本是腾讯服务器上的书架数量，两个口径不同。

---

## 功能总览

| 模块 | 功能 | 用到的开源库 |
|---|---|---|
| 📖 本地书库 | EPUB / PDF / TXT / DOCX / CBZ / XLSX 六种格式在线阅读 | EbookLib、PyMuPDF、mammoth、epub.js、SheetJS |
| 🔗 链接收藏 | 粘贴链接：公众号与网页抓正文转 Markdown 存档；抖音、小红书、B站存卡片跳原文 | trafilatura、wechat-article-parser、markdownify |
| 📕 微信读书 | 同步自己的书架、笔记、阅读统计 | 腾讯官方 WeChatReading Skill 网关 |
| 🍅 番茄小说 | 粘贴链接，章节目录本地化，点章节跳原网页 | f2（a_bogus 签名） |
| 🧮 题目库 | 拍照或上传题图，OCR 识别成 LaTeX 存档，可手动修正，可切换识别模型 | GLM-OCR 0.9B / Xiaomi-OCR-0 0.8B（界面可选）/ pix2tex（兜底） |
| 🤖 内嵌 Agent | 对当前书、文章、题目提问，上下文来自本地书库 | openai 兼容接口 + Chroma 本地向量 |
| 🧠 DeepTutor（内置） | 检索结果就地深度解题 / 问答的学习助手，随项目根 `DeepTutor\\` 内置 | deeptutor（独立 venv），由书库桥接调用 |
| 📁 文件夹挂载 | 挂载本地文件夹批量入库，引用式不复制，文件缺失时灰显 | 自研，参考 Kavita 的挂载模型 |
| 🔎 全文检索（课程实验） | 33.7 万块统一索引检索页，书与论文同库，词法召回 + 交叉编码器重排 | bge-m3、bge-reranker-v2-m3、FAISS |

---

## 架构

```mermaid
graph TD
    UI["index.html / reader / rag_search / lan"] --> APP["app.py · 55 个路由"]
    APP --> DB["db.py · items 单表"]
    APP --> BOOKS["books.py · 六格式解析"]
    APP --> LINKS["links.py · 链接分层存档"]
    APP --> WEREAD["weread.py · 官方网关"]
    APP --> FANQIE["fanqie.py · 目录接口"]
    APP --> PROB["problems.py · OCR"]
    APP --> AGENT["agent.py · L1 关键词 / L2 向量"]
    APP --> DT["agent_dt.py · DeepTutor 桥"]
    APP --> RAG["rag/ · 33.7 万块检索（课程实验）"]
    AGENT --> DB
    AGENT --> VEC["Chroma + bge-small-zh-v1.5"]
    RAG --> IDX2["data/index_v2 · FAISS + 学习型稀疏"]
    BOOKS --> FS["data/：books、covers、snapshots、problems"]
    LINKS --> FS
```

十八个业务模块，5,485 行（含 `app.py` 1,724 行）；前端四个模板（index、reader、rag_search、lan），2,850 行；55 个路由、52 个唯一路径；`rag/` 7,353 行（57 个文件）。模块之间的实际依赖（236 节点、503 边）见 `docs/graph/架构总览.html`。检索语料是独立的 54.9 GB 书库（6,625 个文件），与 items 表里的 519 条不是同一套数据；语料清单与获取方式见下文「数据与获取方式」。

---

## 运行方式

### 方式 A：双击 `start.bat`（日常启动）

1. 双击项目根目录的 `start.bat`（或桌面上的「个人书库」快捷方式）。
2. 控制台窗口打开，几秒后浏览器自动打开 `http://127.0.0.1:5077`。
3. 数据都在项目根目录的 `data/` 文件夹里。
4. 关掉控制台窗口，服务就停了。
5. 同一 WiFi 下的手机或别的电脑，可以访问控制台里打印的局域网地址（注意这个界面没有密码）。

不想留窗口就用 `start-ailib-silent.vbs`，日志写到 `logs\app.log`；要停就双击 `stop-ailib.bat`。

`start.bat` 只是转发到 `start-ailib.ps1`，真正的配置（端口、DeepTutor 路径）在 ps1 开头几行。

前提是 venv 和依赖已经装好，也就是方式 B，做一次就够。

### 方式 B：首次安装

双击 `install.bat`。它会建 venv、装核心依赖、跑一遍自检，最后分别问要不要装题目 OCR 和本地向量检索。想手动来也可以：

```bat
:: 1. 安装 Python 3.10+（安装时勾选 Add to PATH）
:: 2. 进入项目目录，建虚拟环境
cd /d 你的路径\ai-library
python -m venv venv

:: 3. 装依赖
venv\Scripts\pip install -r requirements.txt

:: 4. 可选：题目 OCR
::    主后端 GLM-OCR 0.9B（2.5GB 权重，不入库，从 ModelScope 拉，实测 32MB/s）
::    第二后端 Xiaomi-OCR-0 0.8B（1.7GB，代码/长文本截图更完整，慢 5–8 倍）
::    只想下一家就 --model glm 或 --model xiaomi
venv\Scripts\python.exe scripts\download_ocr_model.py --model all
::    兜底 pix2tex（纯公式图能用，整题会乱码，可选）
venv\Scripts\pip install "pix2tex[gui]"

:: 5. 可选：本地向量检索
venv\Scripts\pip install chromadb fastembed

:: 6. 检查环境，缺什么会直接列出来
venv\Scripts\python.exe selfcheck.py

:: 7. 启动
venv\Scripts\python.exe app.py
```

浏览器打开 `http://127.0.0.1:5000` 即可。

### 检索页（课程实验模块）

地址 `http://127.0.0.1:5000/rag`。服务启动时就在后台预加载 33.7 万块索引与重排模型（约 142 秒），页面打开时直接显示加载状态；就绪后输入书名、章节名或正文里的一句话即可检索。同一查询会走 128 条进程内缓存，重复查询 0 ms 返回。结果分为「书籍 / 论文」两类，带分类、章名与页码。

依赖 `faiss-cpu`、`torch`、`transformers`；模型权重在 `models/bge-m3`、`models/bge-reranker-v2-m3`，索引在 `data/index_v2`（约 3 GB）。索引缺失时页面会提示加载失败，先跑 `python -m rag.build_index_v2`（全量，约 2.4 小时）。只想加一本书时用增量：`python -m rag.incremental add --text 新书.txt --book "书名"`，实测 150 块 61 秒，旧查询零漂移；`status` 核对五处产物，`rollback` 退回上一批。检索页可以勾选“每书≤2条”，把同书霸榜压下去；这个开关默认关闭，因为 E11 实测它会把 R@10 从 0.5933 压到 0.4706。

---

## 功能详解

### 1. 书架

上传 EPUB / PDF / TXT / DOCX / CBZ / XLSX，卡片网格展示，PDF 自动提取首页当封面，点卡片进阅读页。

阅读器按格式分开：EPUB 交给 epub.js 分页；PDF 用 PyMuPDF 在服务端渲染页图，支持目录、书签、页码跳转、缩放、单双页；CBZ 复用 PDF 的翻页交互；TXT 先做编码探测；DOCX 用 mammoth 转 HTML；XLSX 用 SheetJS 在前端画成表格。

设计上的取舍：书、链接、题目共用一张 `items` 表，用 `type` 区分。参考了 Kavita 和 Karakeep 的条目加标签做法，好处是列表、搜索、Agent 取上下文都只处理一种数据结构，代价是每加一种内容类型都要确认旧分支没被影响。

### 2. 链接收藏

粘贴链接回车，按平台分两种处理：

- 公众号和普通网页，抽正文转成排版好的 Markdown 存到本地，阅读页直接渲染，末尾留一个跳转原文的按钮。
- 抖音、小红书、B站这类抓不到正文的，存一张卡片，写标题、作者、封面和原文地址。

判断依据不只看域名。抓回来的正文如果命中壳页特征（标题只有十来个字，或者正文里出现平台固定的客服电话、地址），就判定没拿到真内容，退回卡片。微信验证页拦下来的时候，库会明确提示，也可以改走手动粘贴正文存档。

抓不到全文就退一步存卡片，至少原文地址还在，点一下就跳回去。

### 3. 微信读书

走腾讯官方的 WeChatReading Skill 网关，`POST https://i.weread.qq.com/api/agent/gateway`，用 `wrk-` 开头的 Bearer Key 鉴权。

拿 Key 一次就够：打开 `https://weread.qq.com/r/weread-skills`，登录，取 API Key，粘贴到书库「设置」页保存，然后到「微信读书」页同步书架、笔记和阅读统计。同步会自动去重。

为什么走官方网关：这个平台没有公开 API，官方给 Agent 开了这条通道。Key 是用户自己申请的，程序只读本人账号里的数据，不做逆向。

### 4. 番茄小说

粘贴番茄的书页链接，用 `f2` 生成 a_bogus 签名，请求网页端的目录接口，把章节列表存到本地，点章节跳回原网页读。

只做目录的原因：a_bogus 由网页里的 JS 混淆计算，在浏览器环境能复现；正文还需要设备级签名，这一步复现不了。搜索接口另有 Bdturing 风控，也走不通。

### 5. 题目库

拍照或上传题图，OCR 识别成「中文题干 + 行内 LaTeX」存进库，识别错了可以手改。页面顶部有下拉框，可以选这次用哪个模型跑。

两个 VLM 后端：

1. **GLM-OCR 0.9B**（智谱，MIT，2.5 GB）：日常默认。8 张公式图（4 式 × 干净/翻拍）全对，中文题块也对；单张 0.5–1.4 秒，显存 2.9 GB。缺点是代码类长截图会漏行，53 行的代码图只出 20 行。
2. **Xiaomi-OCR-0 0.8B**（小米，Apache-2.0，1.7 GB）：代码/长文本更完整，同一张代码图 1562 字符全出，矩阵下标也对；显存 1.9 GB。代价是慢，单张 3.4–11.7 秒，全屏代码图 80 秒（缺 `causal_conv1d` / `flash-linear-attention` 优化核）。

权重放 `models/GLM-OCR` 与 `models/Xiaomi-OCR-0`，用 `scripts/download_ocr_model.py --model all` 从 ModelScope 拉（HF 直连拉大文件实测 0.01 MB/s，不通）。模型懒加载，没下权重时应用照常启动，题图只存档不识别。

pix2tex 留作兜底：只认纯公式图，4 张里只对 1 张（a→∂、c/d→C/Q），整题丢进去就是乱码。它的价值只剩「两个 VLM 权重都没下时还能出点东西」。

后端怎么选：环境变量 `AILIB_OCR_BACKEND=auto|glm|xiaomi|pix2tex` 定默认（auto 是 glm 优先），页面上每次上传可以临时改。

### 6. 内嵌 Agent

对当前这本书、这篇文章或这道题提问，上下文从本地库里取。

- **L1（默认）**：关键词命中打分，筛 Top-N 条放进上下文，装不装向量库都能用。
- **L2（增强）**：Chroma 加 `bge-small-zh-v1.5` 做向量检索，装了才启用；没装自动退回 L1。

模型接口用 openai 兼容协议，设置页填 base_url、api_key、model 三项，DeepSeek、通义千问、豆包、本地 Ollama 都能接。

没有引入 LangChain 或 LlamaIndex。要的东西不多：取上下文、拼提示词、流式返回，自己写一遍更清楚。

它和直接问通用助手的区别有三点：一是读写本地数据库，上下文来自你的书库；二是提示词限定只依据本地内容作答，找不到就说找不到；三是接口走 openai 协议，换模型只改三个配置项。

### 7. DeepTutor 对接（内置）

开源解题 Agent `deeptutor` **已内置在项目根目录 `DeepTutor\\`**（与 `ai-library\\` 同级，独立 venv `.venv-dt`），书库脚本自动用相对位置 `..\\DeepTutor`，不需要外部绝对路径；`start-ailib.ps1` / `app.py` 会设好 `DEEPTUTOR_ROOT` 与 `DEEPTUTOR_PYTHON`。检索结果可就地问 DeepTutor、题目 OCR 的 LaTeX 可一键发给 DeepTutor CLI。原始独立安装说明见 `DEEPTUTOR_SETUP.md`（仅换机重装时参考）。

### 8. 文件夹挂载

挂一个本地文件夹进来，批量入库，只记路径不复制文件。源文件被移走或删掉时，卡片灰显，不会静默消失。

---

## 目录结构

```
ai-library/
├── app.py            # Flask 入口与 55 个路由
├── paths.py          # 数据根目录解析（本地 ./data，云端 AILIB_DATA）
├── db.py             # SQLite：items 单表 + settings + 分类
├── books.py          # 六种书格式的解析与页图渲染
├── links.py          # 链接平台判别、正文抓取、卡片
├── weread.py         # 微信读书官方网关
├── fanqie.py         # 番茄目录接口（a_bogus 签名）
├── problems.py       # 题目 OCR（懒加载）
├── agent.py          # 内嵌 Agent：L1 规则 / L2 向量
├── agent_dt.py       # DeepTutor CLI 桥接
├── templates/        # index（主界面）、reader（阅读页）、rag_search（检索）、lan（手机）
├── static/           # 本地化前端库（epub.js、markdown-it、SheetJS、tailwind）
├── data/             # 运行时生成（不提交）：library.db、books、covers、snapshots、index（检索索引）
├── rag/              # 检索实验：分块、三表征索引、重排、LoRA 微调、评测、增量入库（57 个文件）
├── tests/            # 回归测试（8 个文件 53 条，约 30 秒跑完）
├── models/           # 本地模型权重（不提交）：bge-m3、bge-reranker-v2-m3、LoRA 适配器
├── docs/             # 项目说明、流程、交付说明、报告、架构图
├── build.spec        # PyInstaller 配置（可选）
├── start.bat         # 双击启动
├── install.bat       # 首次安装
├── selfcheck.py      # 环境自检（不参与运行）
├── requirements.txt  # 依赖清单
├── requirements-dev.txt  # 开发依赖（pytest）
├── requirements-deploy.txt  # 云端依赖（基础依赖 + gunicorn）
├── Dockerfile        # 容器部署
├── render.yaml       # Render 蓝图
├── CHANGELOG.md      # 变更记录
├── 语料清单.csv      # 6,625 个语料文件的复点清单（编号/类别/扩展名/字节/sha1 前 12 位，不含文件名与正文）
├── arXiv_ids.csv     # 5,000 篇 arXiv 论文编号与链接；scripts/fetch_arxiv.py 可按此重下
├── 其他论文22篇.csv   # 书库 10_论文 下非 arXiv 的 22 个文件清单（含索引块数）
├── demo_mini/        # 13 本公版书 + BM25 最小 Demo（仅交付包附）
└── DEEPTUTOR_SETUP.md
```

---

## 数据与获取方式

| 资源 | 获取方式 |
|---|---|
| 电子书语料（6,625 个文件、54.9 GB、11 类） | 不公开分发（版权 / 体积 / 隐私）。随仓库给 `语料清单.csv`（6,625 行，不含文件名与正文）；重建脚本见 `rag/split_books.py`、`rag/build_index_v2.py` |
| arXiv 论文（5,000 篇，10 个领域各 500） | `arXiv_ids.csv`（含 `https://arxiv.org/abs/<id>` 链接列）；批量重下 `python scripts/fetch_arxiv.py --out arxiv_pdf` |
| 其他论文（22 篇，非 arXiv） | `其他论文22篇.csv`（22 行：文件名、位置、字节、sha1 前 12 位、索引块数）；即书库 `10_论文` 下除 5,000 篇 arXiv 外的 22 个文件，19 篇出 150 块，3 篇无块 |
| 演示语料（13 本公版古籍，2.6 MB） | 取自 GitHub [`JasonWade001/chtxt`](https://github.com/JasonWade001/chtxt)（commit `6623a45`，公有领域，繁转简）；见交付包 `demo_mini/DATA_SOURCE.md` |
| 训练对样例（254 对） | 交付包 `demo_mini/pairs_demo.jsonl`，`python demo_mini/make_pairs.py` 生成（规则同 `rag/finetune.py`） |
| 模型权重 | ModelScope：`BAAI/bge-m3`、`BAAI/bge-reranker-v2-m3`、`ZhipuAI/GLM-OCR`、`xiaomi-research/Xiaomi-OCR-0`；下载脚本 `scripts/download_ocr_model.py` |

完整说明（含评测集与引用）见交付包 `数据集说明.md` 第十节「来源与下载地址」。

---

## 文档索引

| 文档 | 回答什么 |
|---|---|
| `docs/项目说明.md` | 项目定位、七个模块、数据模型、选型理由、能力边界 |
| `docs/项目流程.md` | 安装启动顺序、三类内容入库链路、阅读与 Agent 流程、开发验证 |
| `docs/交付说明.md` | 交付清单、环境要求、实跑验证结果、未完成项 |
| `docs/部署说明.md` | 云端部署三条路线、环境变量、线上限制 |
| `docs/文档索引.md` | 八份文档的分工与三条阅读路线 |
| `docs/项目报告.md` | 课程报告全文，含源码档案 |
| `docs/graph/架构总览.html` | 模块依赖图与调用矩阵 |
| `CHANGELOG.md` | 变更记录 |

---

## 常见问题

**双击 `start.bat`，窗口一闪就没了**
先双击 `install.bat`。或者在该目录执行 `venv\Scripts\python.exe selfcheck.py`，缺什么会逐条列出来。

**提示 5000 端口已被占用**
上一次的 python 进程没退干净。在任务管理器里结束 `python.exe`，再双击 `start.bat`。

**浏览器打开是空白页，或者一直转圈**
服务还在初始化，首次渲染要编译模板、读 519 条记录。控制台里出现 `Running on http://0.0.0.0:5000` 就说明已经就绪，等几秒刷新一次。

**TXT 打开全是乱码**
文件可能是 GBK 编码。系统会自动探测，极少数探测失败的文件另存为 UTF-8 再导入即可。

**题目照片不识别公式**
没装 pix2tex，题图只存档不识别。装法：`venv\Scripts\pip install "pix2tex[gui]"`。

**Agent 说"没有找到相关内容"**
一是库里确实没有相关条目，二是没装 chromadb 和 fastembed，降级到了关键词检索。装完这两个依赖再重启服务，Agent 会自动切到向量检索。

---

## 打包成 exe（可选）

日常使用不需要打包，双击 `start.bat` 就够了。这一节留给需要单文件分发的情况。

```bat
.\venv\Scripts\pyinstaller.exe build.spec --noconfirm
:: 产物在 dist/ai-library.exe
```

打包说明见 `build.spec` 注释：模板、静态资源、OCR 权重打进 exe 内部（只读），数据运行时建在 exe 同目录（可写）；排除 chromadb 与 fastembed（Agent 降级 L1）、f2（番茄降级）。耗时约 10 到 30 分钟，产物约 443MB。

双击 exe 打开的仍然是浏览器界面，还会多弹一个控制台窗口，所以这个项目最终改成用 `start.bat`。

---

## 推送到 GitHub

仓库已推送：`https://github.com/zrx-11/ai-library` ，`main` 分支与本地一致。

后续改动三步走：

```bat
git add -A
git commit -m "改动说明"
git push
```

---

## 部署成在线站点

代码已经支持云端运行：数据目录读 `AILIB_DATA`，端口读 `PORT`，设置 `AILIB_PASSWORD` 即启用访问密码。仓库里附带 `Dockerfile` 和 `render.yaml`。

三条路线的步骤和限制写在 `docs/部署说明.md`。两个要点先记住：`data/` 不在仓库里，线上启动是空书架；公网必须设密码，否则任何人都能读写。

---

## 致谢

| 项目 | 借鉴点 |
|---|---|
| [Kavita](https://github.com/Kareadita/Kavita) | 书架卡片网格、按格式分阅读器、文件夹挂载模型 |
| [Karakeep](https://github.com/karakeep-app/karakeep) | 粘贴链接收藏的交互、条目加标签的数据模型 |
| [ArchiveBox](https://github.com/ArchiveBox/ArchiveBox) | URL 到本地快照的存档模型 |
| [Wallabag](https://github.com/wallabag/wallabag) | 稍后读体验 |
| [pix2tex / LaTeX-OCR](https://github.com/lukas-blecher/LaTeX-OCR) | 数学公式识别 |
| [trafilatura](https://github.com/adbar/trafilatura) | 网页正文提取 |
| [wechat-article-parser](https://github.com/wechat-article-parser/wechat-article-parser) | 公众号图文解析 |
| [f2](https://github.com/Johnserf-Seed/f2) | 番茄 a_bogus 签名 |
| [epub.js](https://github.com/futurepress/epub.js) | EPUB 浏览器渲染 |
| 腾讯 [WeChatReading Skill](https://weread.qq.com/r/weread-skills) | 微信读书官方网关 |

## License

MIT License，见 `LICENSE`。
