# 变更记录

按时间倒序，只记影响使用或值得回看的内容。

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
