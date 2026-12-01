# 变更记录

按时间倒序，只记影响使用或值得回看的内容。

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

- 三盘整合书库：C / D / Z 三盘电子书去重合并到 `D:\library\书库`，6,608 个文件、54.9 GB、11 个分类；发现 `Z:\团队空间\g&z` 与 `D:\01-资料\library\gezi` 是同一批文件的镜像（675 组重复、30 GB），已去重。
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
