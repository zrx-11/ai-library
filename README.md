# 知枢 · 个人书库 AI-Library

知枢是一个本地优先的个人书库与研读工作台，把电子书、网页文章、笔记和题目放在同一个界面里，提供阅读、全文检索、古文出处核验、专题对读、OCR 和基于书库的问答。

## 云服务器版

**在线地址**：<https://116-62-221-98.sslip.io>

- 部署在 2 核 4G 的 Linux 服务器上，使用 HTTPS 和 HTTP Basic Auth，访问密码由项目维护者另行提供。
- 可在线使用书架、阅读器、笔记、古文研读台、关键词检索和 DeepTutor 学习助手。
- 本地向量索引、本地 OCR、本地 embedding 等重模型能力在该版本中关闭。部署与差异说明见 [Linux 轻量版部署](docs/轻量版部署.md)。

## 功能

### 书架与阅读

- 支持 EPUB、PDF、TXT、DOCX、CBZ、XLSX，以及 Markdown 笔记、网页/公众号文章存档和链接卡片。
- 书架提供分类、标签、搜索、上传去重、PDF 封面与书签目录读取。
- 阅读器按格式渲染：EPUB 分页，PDF 逐页与单双页切换，TXT 自动识别编码，DOCX 转 HTML，CBZ 翻页，XLSX 表格展示。
- 笔记可导出到 Obsidian 目录；仓库同时提供 Obsidian 插件，用于在笔记中检索书库、插入命中段落或对单条内容发起 DeepTutor 问答。
- 可选接入微信读书（需自备 API Key）与番茄小说目录。

### 古文辨源与研读台

- 内置 13 本公版古籍语料，对输入的摘录做出处判定和候选排序，并回到原文核对书名、行号与上下文。
- 支持“同句多书”对读、专题材料检索与对读、引文编号收藏，以及 Markdown / JSON 导出。
- `study.py` 是独立研读台，只依赖 Python 3.12 标准库；`reproduce.py` 可重新训练并复算分类指标。

### 全库检索

- 书籍和论文统一切块，块元数据保留“书名 > 章名”、页码、作者与年份。
- 支持关键词召回、向量召回、分数融合和交叉编码器重排，结果可定位到书名、章节或页码。
- 检索页位于 `/rag`，需要自备语料、索引和本地模型；轻量版与便携版关闭该功能。

### OCR 与题目处理

- 扫描件和题图支持 GLM-OCR 0.9B、Xiaomi-OCR-0 0.8B，以及纯公式场景的 pix2tex。
- 识别结果可保存为题目或 LaTeX 文本，识别错误可手动修改。模型权重不随仓库分发。

### 书库问答

- 阅读页提供“查原文”“问本文 / 问当前页”“问书架”三种范围。未配置模型时退回本机字面检索，配置后由模型基于选定范围生成回答。
- 模型接口兼容 OpenAI 协议，可填写 DeepSeek、通义千问、豆包、Ollama 或其他兼容服务。
- DeepTutor 学习助手支持问答、深度解题、出题、学习路径和课程研习，回答自动保存为书架笔记并支持续聊。
- 问答接口支持 SSE 流式输出，服务端复用 OpenAI 客户端连接。

### 外部集成

- **LearnHarness**：通过官方本地插件 API v1 注册 4 个只读工具（书目浏览、混合检索、PDF 页文本、条目正文），与 LearnHarness 独立进程并列运行。详见 [LearnHarness 集成说明](docs/LearnHarness集成说明.md)。
- **Obsidian**：仓库附带桌面插件，可检索本机书库并把段落插入当前笔记。
- **DeepTutor**：桌面完整版可接独立安装的 DeepTutor CLI，便携版内置 API 直连模式。详见 [DeepTutor 配置](DEEPTUTOR_SETUP.md)。

## 版本与下载

| 版本 | 入口 | 说明 |
| --- | --- | --- |
| 云服务器轻量版 | <https://116-62-221-98.sslip.io> | 2 核 4G Linux 常驻，HTTP Basic Auth，本地重模型关闭 |
| Windows 完整版 | [Windows 完整版说明](deploy/windows-full/README.md) | 本机运行，支持本地 OCR、向量检索、DeepTutor 与 LearnHarness |
| Windows 便携版 | [v1.1.1 Release](https://github.com/zrx-11/ai-library/releases/tag/v1.1.1) | 免安装 ZIP，解压后运行 `知枢书库.exe`，不需要另装 Python 或 Node |
| Android 便携版 | [v1.1.1 Release](https://github.com/zrx-11/ai-library/releases/tag/v1.1.1) | arm64 APK，Android 11 及以上，内嵌 PRoot + Ubuntu rootfs，免 root、免 Termux |

便携版源码与构建步骤见 [`portable/`](portable/README.md)。

## 快速开始

### Windows 完整版

需要 Python 3.12。在仓库根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_local.py
```

默认打开 <http://127.0.0.1:5077/>。首次启动为空书架，可在页面导入书籍或保存 Markdown 笔记。只体验界面和示例数据时运行 `run_local.py --demo`；换端口使用 `--port 5078`。

OCR、本地向量模型、全库索引和 DeepTutor 按需安装，未配置时书架、阅读、笔记、研读台和关键词检索仍可使用。详细说明见 [Windows 完整版](deploy/windows-full/README.md) 和 [环境与依赖说明](环境与依赖说明.md)。

### 独立研读台

无需安装第三方库：

```powershell
python -S -B -X utf8 study.py --check
python -S -B -X utf8 study.py
```

启动后默认为 <http://127.0.0.1:5088/study>，端口被占用时自动切换。复算分类和原文核验实验：

```powershell
python -S -B -X utf8 reproduce.py
python -S -B -X utf8 scripts/audit_sources.py
python -S -B -X utf8 scripts/audit_positions.py
```

### 便携版

从 [v1.1.1 Release](https://github.com/zrx-11/ai-library/releases/tag/v1.1.1) 下载对应文件：

- Windows：解压 `zhishu-windows-portable-v1.1.1.zip`，双击 `知枢书库.exe`。
- Android：安装 `zhishu-android-arm64-v1.1.1.apk`，首次启动会解压内置运行环境，约需 1～3 分钟。
- 书库问答需要在设置页填写 OpenAI 兼容 API 的 Base URL、Key 和模型名；不填写不影响本地阅读、笔记和搜索。
- 校验和见 Release 中的 `SHA256SUMS.txt`，Android 操作见 `android-usage-zh-v1.1.1.txt`。

### Linux 轻量版

适用于 2 核 4G 服务器，关闭本地 torch、transformers、chromadb、fastembed 等依赖，模型能力改用外部 API：

```bash
sudo -u ailib bash deploy/lightweight/install.sh
```

完整步骤（含数据迁移、DeepTutor、embedding、systemd、Caddy 与 Docker 路线）见 [Linux 轻量版部署](docs/轻量版部署.md)。

## 数据与配置

- 默认数据目录为 `data/`，包含 SQLite 数据库 `library.db`、快照、封面和上传文件；可用 `AILIB_DATA` 指定其他可写目录。
- 挂载书库目录用 `AILIB_BOOK_DIR`，Obsidian 导出目录用 `AILIB_OBSIDIAN_DIR`。
- 服务器部署常用环境变量：`AILIB_LIGHTWEIGHT=1`、`AILIB_WARMUP=0`、`AILIB_PASSWORD`（访问密码）、`AILIB_REQUIRE_PASSWORD=1`。
- API Key、Cookie、`.env`、`data/`、个人书籍和模型权重均属于本机数据，不应提交到仓库。
- 使用外部模型时，所选摘录与问题会发送到对应服务商；扫描件 OCR、向量索引等本地能力在数据不离开本机的情况下运行。

## 目录结构

| 路径 | 内容 |
| --- | --- |
| `app.py`、`run_local.py`、`db.py`、`paths.py` | Flask 服务、本机启动、SQLite 数据与路径配置 |
| `templates/`、`static/` | 书架、阅读器、研读台、检索页与前端脚本 |
| `study.py`、`provenance.py`、`reproduce.py` | 独立研读台、古文辨源模型与复算脚本 |
| `reading.py`、`books.py`、`book_files.py`、`links.py` | 阅读、书目、文件与文章归档 |
| `rag/`、`page_align.py`、`page_locate.py` | 索引构建、混合检索、重排与页码对齐 |
| `ocr_vlm.py`、`ocr_xiaomi.py`、`problems.py` | OCR 与题目处理 |
| `agent.py`、`agent_dt.py`、`dt_sidecar.py`、`learnharness_builtin.py` | 书库问答、DeepTutor 桥接与内置工作台 |
| `portable/`、`deploy/` | Windows / Android 便携版构建与服务器部署文件 |
| `integrations/`、`obsidian-plugin/` | LearnHarness 插件与 Obsidian 插件 |
| `classics/`、`tests/`、`scripts/` | 公版古籍数据、测试与复算脚本 |

## 文档

- [项目说明](docs/项目说明.md)：模块划分、数据模型、技术选型与能力边界。
- [底层逻辑与算法原理](docs/AI-Library底层逻辑与算法原理.md)：古文辨源、原文核验、专题对读、全库检索与问答的推导和实验。
- [古文辨源实验](classics/README.md) 与 [专题对读实验](docs/专题对读实验.md)：训练设置、对照实验和复算方式。
- [检索实验记录](docs/检索实验v2记录.md)：语料统计、分块、索引、评测与结果。
- [研读台与复现](研读台与复现.md)：独立研读台操作与实验复现。
- [数据集说明](数据集说明.md) 与 [资料与引用](资料与引用.md)：语料来源、许可与第三方代码。
- [中文知识图谱](docs/中文知识图谱.md)：模块分层、调用关系与代码导览。
- [轻量版部署](docs/轻量版部署.md)、[部署说明](docs/部署说明.md)：服务器部署、环境变量与反向代理。
- [LearnHarness 集成说明](docs/LearnHarness集成说明.md)、[DeepTutor 配置](DEEPTUTOR_SETUP.md)：外部工具接入。
- [更新记录](CHANGELOG.md)：版本变更。

## 许可

项目自有代码采用 [MIT 许可](LICENSE)。第三方库、字体、模型和数据遵循各自原有许可；随仓库分发的古籍文本均为公版材料，个人语料、索引和模型权重不在仓库内。