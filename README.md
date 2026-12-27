# 个人书库 AI-Library

[底层逻辑与算法原理（完整版）](docs/AI-Library底层逻辑与算法原理.md) 从“温故而知新”讲到分类训练、原文核验、对读、全库检索与问答。第 8 章逐项拆解误判，第 18 章提供复算代码。

课程交付配套：[notebook.ipynb](notebook.ipynb)（在源码目录一键运行的辨源复现实验，含损失曲线、混淆矩阵与 076 分差拆解）；[算法原理一：古文辨源与逻辑回归](docs/算法原理_古文辨源与逻辑回归.md)；[算法原理二：专题对读与检索问答](docs/算法原理_专题对读与检索问答.md)。在线轻量版：<http://116-62-221-98.sslip.io>（启用 HTTP Basic Auth，访问口令由组员另行提供）；开源仓库：<https://github.com/zrx-11/ai-library>。

课程项目将本地书架和“知枢”研读台连在一起。用户可以查古文出处、定位原句、对照讲义、给结论保留引文，也能把文件、链接和笔记放进自己的书架。以下命令以当前源码目录为工作目录，适用于 Python 3.12。先完整解压 ZIP。

## 第一次打开

| 你要做的事 | Windows 入口 | 看到什么算成功 |
|---|---|---|
| 答辩前检查 | [答辩自检.bat](答辩自检.bat) | 末行 PASS，临时端口已释放 |
| 核验分类与引文 | [启动离线研读台.bat](启动离线研读台.bat) | “古文辨源”选“同句多书”，能找到两书的原句 |
| 体验书架与阅读器 | 安装下方书架依赖后双击 [启动演示书架.bat](启动演示书架.bat) | 13 本公版书和 1 篇示例笔记，运行数据与个人库分开 |

在 macOS、Linux 或 Windows 终端运行 `python -S -B -X utf8 study.py --check` 也能自检。它临时启动本机服务，逐项检查页面资源、13 本书、分类重训和两个出处，结束即退出。正式展示另运行 `python -S -B -X utf8 study.py`。

## 两个版本入口

同一份源码通过部署方式区分两个版本，无需维护两套代码：

| 版本 | 适用环境 | 入口 |
| --- | --- | --- |
| **Windows 完整版** | 本机 Windows，保留本地 OCR、本地向量检索与 DeepTutor 完整配置 | [Windows 完整版说明](deploy/windows-full/README.md)，根目录 `start-ailib.bat` / `run_local.py` |
| **Linux 服务器轻量版** | 2 核 4G 服务器常驻，本地模型关闭/替换为 API | [轻量版部署](docs/轻量版部署.md)，`AILIB_LIGHTWEIGHT=1` 与 `deploy/lightweight/` |

## 便携版（Windows / Android）

v1.1.1 提供免安装的 Windows 便携包与 Android 单 APK（内嵌 PRoot + Ubuntu 24.04 arm64 rootfs，免 root、免 Termux）。两版都内置 OpenAI 兼容 API 直连版 DeepTutor 与 LearnHarness，不需要另装 DeepTutor、Python 或 Node；DeepTutor 问答采用 SSE 流式输出并复用 OpenAI 客户端连接。

- 成品下载：[v1.1.1 Release](https://github.com/zrx-11/ai-library/releases/tag/v1.1.1)（Windows ZIP / Android arm64 APK / 使用说明 / SHA256SUMS）
- 运行源码与构建工程：[`portable/`](portable/README.md)（Windows PyInstaller spec、Android manifest/Java/`build_apk.sh`、图标与构建文档）
- 验证与避坑：[portable/验证记录.md](portable/验证记录.md)、[portable/方案调研与避坑记录.md](portable/方案调研与避坑记录.md)

## 路径一　无需安装第三方库

```powershell
python -S -B -X utf8 reproduce.py
python -S -B -X utf8 scripts/audit_sources.py
python -S -B -X utf8 scripts/audit_positions.py
python -S -B -X utf8 study.py
```

第一条从 [13 本公开文本](classics/DATA_SOURCE.md) 重建模型，对照训练与预测结果，成功时末行以 PASS 开头。第二条输出按书统计、混淆矩阵、核查失败分布、训练顺序敏感性。第三条分别留出每本书的五段不同位置并重训，列出各书命中数、分类与原句的交叉统计、076 段全部特征。第五个位置与主实验相同。最后一条默认启动 <http://127.0.0.1:5088/study>，端口被占用时自动换用空闲端口，以终端显示的地址为准。环境里没有 `python` 时，Windows 可将其换成 `py -3.12`。端口冲突时用 `--port 5098`，不需要自动打开浏览器时加 `--no-browser`。按 Ctrl+C 退出服务。

- **古文辨源**　输入“温故而知新”，查看《中庸》59 行和《论语》65 行，比较前三候选。点“对读这 2 处引文”可把两段后文和行号并列保存，再写下判断。也可输入“关关雎鸠在河之洲窈窕淑女君子好逑”，检查《诗经》第 11～12 行。行号只对应随包 TXT。
- **实验**　点击“开始实验”，等待实际重训结束。主模型 769 个训练窗，213 个测试窗，5,592 维，首选 160，前三 198，宏 F1 为 0.6372。单字对照首选 152，11 次改对、3 次改错。第 076 段展示字词分差。
- **专题对读**　在“对读”中试读两份讲义。检索“随机划分”，比较适用条件，收下两段引文给结论加编号，选择导出范围。JSON 备份可恢复整个研读台，可能含全文与私人笔记。Markdown 适合分享选定内容。
- **离线范围**　页面由 `study.py` 在本机提供，课程训练只读 `classics/books`。不使用个人数据库或生成服务。研读材料保存在当前浏览器、主机及端口下，换设备前请先备份。[更多操作](研读台与复现.md)

## 路径二　完整书架和独立演示书架

首次安装依赖需联网。下面使用 Windows PowerShell，在当前目录新建虚拟环境。macOS 或 Linux 将 `.\.venv\Scripts\python.exe` 替换为 `.venv/bin/python`。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-library.txt
.\.venv\Scripts\python.exe run_local.py --demo
```

`--demo` 自动选择空闲的本机端口，启动临时的 13 本公版书和一篇示例笔记。可打开《论语》，进入“链接与笔记”读“两处出处”，然后点“研读台”复核。真实个人数据库和书籍不参与演示。正常退出清理临时服务端数据。浏览器保存的数据独立于服务端，演示时建议使用独立浏览器窗口。

```powershell
.\.venv\Scripts\python.exe run_local.py
```

不加 `--demo` 运行个人书架，默认 <http://127.0.0.1:5077/>。可用 `--port 5078` 或 `--port 0`。初次启动为空，点击导入书籍或保存 Markdown 笔记。已存档文章可在站内阅读，丢失文件时尝试读取副本并提示。纯外链卡片须到原站，小说目录不含各章全文。疑似机器名的 PDF 尝试利用本地元信息恢复标题，用户可在书目菜单手动改名，仍可按旧文件名搜索。

- 默认数据库、快照和上传文件位于 `data/`，设置 `AILIB_DATA` 可改用其他可写目录。挂载书库通过 `AILIB_BOOK_DIR` 指定。导出笔记的目录可用 `AILIB_OBSIDIAN_DIR` 设置。请勿把运行后的数据目录重新打包。
- 书架运行入口仅监听本机。个人 AI 问答、微信读书、第三方平台同步、某些站点的文章抓取、OCR、DeepTutor、大库向量索引等需另行配置相应服务或模型。未配置时请使用基础阅读、笔记和研读台。站点和接口可用性随平台变化。
- 设置中填写的账号、Cookie 和 API 信息属于本机个人数据。使用外部模型时所选摘录和问题可能发送给服务商。公开演示无需填写这些信息。

### 选定提问范围

| 阅读页选项 | 去哪里找 | 结果与边界 |
|---|---|---|
| 查原文 | 只在当前材料中做字面检索。PDF 只查已载入的单页或双页 | 用问题前 200 字查找，最多展示 4 处原文。全程在本机执行 |
| 问本文 / 问当前页 | 取同一范围的原文和问题交给已配置的模型 | 未配置时退回本机查找。没有可用材料就停在当前范围，模型失败仍可核对片段 |
| 问书架 | 书架检索默认最多 8 条，每条至多 300 字 | 需要问答模型，可能涉及其他书、笔记或收藏。请先确认服务商和材料授权 |

阅读 PDF 时用工具栏进入研读台，核对书名和物理起止页，再确认选材。目录每批 40 条，可按当前书名、旧文件名、标签或格式筛选。预选阶段只传目录信息，确认后才拷贝正文。扫描页没有文字层时请先做 OCR。服务凭据、个人批注、浏览器备份都不适合作为公开演示材料。

未抓取正文的外链只能回原站。已归档文章优先读快照，文件迁移后会核对同名文件的内容，最后才使用数据库中可能不完整的副本。阅读页会标明来源。站外图片提供手动链接。

## 可选集成　LearnHarness 本地学习工作台

[LearnHarness](https://github.com/amosblomqvist/learnharness) 是独立运行的自适应学习桌面应用（Next.js + Electron，AGPL-3.0）。本项目不合并其源码，而是在同级目录并列运行，并通过官方本地插件 API v1 注册只读工具，让 LearnHarness 的教师、出题与练习 Agent 可以检索知枢书架。

```powershell
# LearnHarness 源码放在 ..\LearnHarness（或用 LEARNHARNESS_ROOT 指定）
.\scripts\install_learnharness_plugin.ps1
.\start-all.ps1
```

双击根目录的 `启动全部.bat`（或运行 `.\start-all.ps1`）会分别打开知枢（<http://127.0.0.1:5077>）与 LearnHarness（<http://localhost:3000>）两个窗口，已在运行的服务会自动跳过；`start-learnharness.ps1` 优先使用同级 `tools\node-v24.18.0-win-x64` 便携版 Node（也可用 `LEARNHARNESS_NODE` 指定），首次运行会自动执行 `npm ci` 与 `npm run plugins:setup`。需 Node.js 24+ 与网络（Windows 上 Node 22.23.2 构建内置插件会崩溃）。内置插件已构建过时脚本会跳过重复构建，更新 LearnHarness 插件源码后加 `-RebuildPlugins` 重建。LearnHarness 启动后，侧栏点击「打开知枢书库桥接」即可打开插件页；首次需到 **Settings → Community plugins** 退出 Restricted mode、Refresh 并启用「知枢书库」。

个人版可在准备好本机索引和模型后手动启动全文索引。端口可达只表明有进程监听，需在插件页实际查到书目才能确认已连接。轻量模式与临时演示关闭本地大库检索，书目浏览、条目阅读与研读台仍可独立使用。课程包不含 LearnHarness 主程序、个人索引或模型。

知枢首页顶部的 **LearnHarness** 入口和「学习助手」标签页的状态卡可直接打开 LearnHarness；插件设置页可配置知枢地址与访问密码（仅回环地址，密码不回显）。详细步骤、工具清单、安全边界与排错见 [LearnHarness 集成说明](docs/LearnHarness集成说明.md)。

## 测试、依赖和来源

[环境与依赖说明](环境与依赖说明.md) 包含安装选择、实测版本与浏览器测试命令。[数据集说明](数据集说明.md) 说明公开语料、历史记录及获取方法。[资料与引用](资料与引用.md) 列数据与第三方代码来源。

```powershell
node scripts/eval_study_compare.cjs
node --test tests/study_topics.test.cjs
.\.venv\Scripts\python.exe -m pip install -r requirements-check.txt
.\.venv\Scripts\python.exe -B -X utf8 -m pytest tests -q -p no:cacheprovider
```

Node.js 24.18.0 可直接运行前两条，免 npm 安装。对读统计的 `compare.both` 应分别为 201、193、195。`--cases` 可输出逐题结果。Python 回归需要扩展依赖。详见 [分类实验](classics/README.md)、[专题对读](docs/专题对读实验.md) 和 [需求与竞品](docs/市场需求与应用场景.md)。

| 入口 | 主要职责 |
|---|---|
| `provenance.py`、`reproduce.py`、`scripts/audit_sources.py`、`scripts/audit_positions.py` | 训练、对照、原句和误差检查 |
| `study.py`、`static/study*.js`、`templates/study.html` | 独立研读台及完整书架内的学习界面 |
| `app.py`、`run_local.py`、`db.py` | Flask 服务、本机启动、数据管理 |
| `reading.py`、`books.py`、`book_files.py`、`book_titles.py`、`links.py` | 阅读、标题和文章归档 |
| `rag/`、`page_align.py`、`page_locate.py` | 大库检索、版本对齐和定位。重建历史大库需要自备相应授权数据与索引 |
| `ocr_vlm.py`、`ocr_xiaomi.py`、`agent*.py` | 可选图像识别、检索增强问答与外部桥接 |

项目自有代码按 [MIT 许可](LICENSE) 提供。第三方库、字体和数据各遵循其原有条款。
