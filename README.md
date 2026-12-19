# 个人书库 AI-Library

[底层逻辑与算法原理（完整版）](docs/AI-Library底层逻辑与算法原理.md) 从“温故而知新”讲到分类训练、原文核验、对读、全库检索与问答。第 8 章逐项拆解误判，第 18 章提供复算代码。

课程项目将本地书架和“知枢”研读台连在一起。用户可以查古文出处、定位原句、对照讲义、给结论保留引文，也能把文件、链接和笔记放进自己的书架。以下命令以当前源码目录为工作目录，适用于 Python 3.12。先完整解压 ZIP。

## 两个版本入口

同一份源码通过部署方式区分两个版本，无需维护两套代码：

| 版本 | 适用环境 | 入口 |
| --- | --- | --- |
| **Windows 完整版** | 本机 Windows，保留本地 OCR、本地向量检索与 DeepTutor 完整配置 | [Windows 完整版说明](deploy/windows-full/README.md)，根目录 `start-ailib.bat` / `run_local.py` |
| **Linux 服务器轻量版** | 2 核 4G 服务器常驻，本地模型关闭/替换为 API | [轻量版部署](docs/轻量版部署.md)，`AILIB_LIGHTWEIGHT=1` 与 `deploy/lightweight/` |

## 路径一　无需安装第三方库

```powershell
python -S -B -X utf8 reproduce.py
python -S -B -X utf8 scripts/audit_sources.py
python -S -B -X utf8 scripts/audit_positions.py
python -S -B -X utf8 study.py
```

第一条从 [13 本公开文本](classics/DATA_SOURCE.md) 重建模型，对照训练与预测结果，成功时末行以 PASS 开头。第二条输出按书统计、混淆矩阵、核查失败分布、训练顺序敏感性。第三条分别留出每本书的五段不同位置并重训，列出各书命中数、分类与原句的交叉统计、076 段全部特征。第五个位置与主实验相同。最后一条启动 <http://127.0.0.1:5088/study>。环境里没有 `python` 时，Windows 可将其换成 `py -3.12`。端口冲突时用 `--port 5098`，不需要自动打开浏览器时加 `--no-browser`。按 Ctrl+C 退出服务。

- **古文辨源**　输入“温故而知新”，查看《中庸》59 行和《论语》65 行，比较前三候选。也可输入“关关雎鸠在河之洲窈窕淑女君子好逑”，检查《诗经》第 11～12 行。行号只对应随包 TXT。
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
| `books.py`、`book_files.py`、`book_titles.py`、`links.py` | 阅读、标题和文章归档 |
| `rag/`、`page_align.py`、`page_locate.py` | 大库检索、版本对齐和定位。重建历史大库需要自备相应授权数据与索引 |
| `ocr_vlm.py`、`ocr_xiaomi.py`、`agent*.py` | 可选图像识别、检索增强问答与外部桥接 |

项目自有代码按 [MIT 许可](LICENSE) 提供。第三方库、字体和数据各遵循其原有条款。
