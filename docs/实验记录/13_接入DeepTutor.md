# 13 书库检索与 DeepTutor 的双向接入

DeepTutor 是 HKUDS 开源的学习助手（agent-native，带 RAG、学习记忆、多智能体解题）。这一节记录两件事：先让它的检索工具直接用 ai-library 的索引（13.1–13.6），再反过来把它嵌回书库检索页，让用户检索完能在同一页面上就地提问（13.7）。前者是底座，后者才是最终形态。

## 13.1 为什么走 provider，不灌库

DeepTutor 默认的 llamaindex provider 会自己切块、自己算 embedding、自己建向量库。照那条路走，同一批 PDF 要重建一次索引：切块参数不同（它按 token，我们按 512 字重叠 64）、中文没有 jieba 分词、没有 BM25 融合、没有 bge-reranker 重排，还要再占十几 GB。E8 到 E11 那四层去重与版本识别的成果也全部作废。

DeepTutor 本身给了另一条路：它已经支持 `lightrag-server`、`ima`、`weknora`、`kiwix` 这几种"连接指针"型 KB——文档和索引都在外面，DeepTutor 只存一个地址，检索时通过 HTTP 问过去。照这个模式加一个 `ai_library` provider，改动面最小，语义也最对：**索引的所有权留在 ai-library**。

## 13.2 改了哪几处

DeepTutor 是 pip 安装的（`deeptutor 1.6.15`，装在 `D:\AI-Projects\DeepTutor\.venv-dt`），所以直接改 site-packages。改动前的原文件备份在 `_patch_backup/`，改后的完整文件归档在 `_patch_ai_library/`。

| 文件 | 改动 |
| --- | --- |
| `services/rag/pipelines/ai_library/pipeline.py` | 新增。实现 `search` / `initialize` / `add_documents` / `delete` 四个方法，检索走 `POST {server_url}/api/rag_search` |
| `services/rag/pipelines/ai_library/__init__.py` | 新增。导出 pipeline |
| `services/rag/factory.py` | 加 `AI_LIBRARY_PROVIDER` 常量、进 `KNOWN_PROVIDERS`、进 `version_matches_provider` 的排除集、加 `_build_pipeline` 分支 |
| `knowledge/kb_types.py` | 加 `AI_LIBRARY_KB_TYPE`，进 `CONNECTED_KB_TYPES`（让 manager 跳过建索引、跳过孤块清理、跳过 embedding 对齐）与 `__all__` |
| `knowledge/manager.py` | 加 `register_ai_library_kb(name, server_url, book, top_k, rerank)` |
| `api/routers/knowledge.py` | 加 `POST /knowledge-bases/probe-ai-library` 与 `POST /knowledge-bases/connect-ai-library` |

`initialize` 与 `add_documents` 直接抛错，`delete` 只返回 True 不删对方的库——这三条是为了让"这里不能灌文档"在接口层就显式失败，而不是悄悄写进一个空目录。

## 13.3 映射关系

ai-library 的每条命中带 `book / chapter / page_start / page_end / text / versions`，转成 DeepTutor 的 source：

```
[1] 机器学习-周志华-书签带目录 · 6.7 · p.153
[书] 机器学习-周志华-书签带目录 > 6.7
.对核函数的研究更早，Mercer 定理[...] 可追溯到1909 年……
```

`versions`（E11 识别出的同组其他书名）保留在 source 里，但没有接进 DeepTutor 的引用卡片——它的 citation 结构没有这个字段，硬塞会被前端丢掉。

`book` 参数可以绑到单个 KB：建一个 `ai-library-机器学习` 的指针，检索就只在那本书里走。这是把方案 B 的"显式选书"从网页搬到了 DeepTutor 的 KB 列表里。

## 13.4 实测

注册两个指针（`ai-library-全库`、`ai-library-机器学习`），后端 8001、前端 3782 都拉起来：

| 场景 | 命令 | 结果 |
| --- | --- | --- |
| 列库 | `deeptutor kb list` | 三个库，`ai-library-全库` 为默认，provider 显示 `ai_library` |
| 全库检索 | `deeptutor kb search ai-library-全库 "梯度下降 学习率"` | 命中《机器学习个人笔记完整版v4-21》4.4 梯度下降法实践2-学习率 p.52、《动手学深度学习》11.3.3 自适应方法 p.468 |
| 限书检索 | `deeptutor kb search ai-library-机器学习 "支持向量机 核函数"` | top-1 落在周志华《机器学习》6.7 核函数 p.153 |
| 前端 | `http://localhost:3782/knowledge-bases` | Knowledge Center 列出三个库，两个 ai-library 指针带 `Ai_library` 标签 |

延迟 776–864 ms，与直接调 Flask 接口一致，多出来的是 DeepTutor 这层的序列化开销。

## 13.5 现在的边界

1. **LLM 曾经没配，现已可用**。早期启动日志一直报 `No active LLM model is configured`，根因不是没配 key，而是所有 workspace 记录的 `path` 都指着一个已删除的旧目录（`C:\Users\asus\Desktop\DeepTutor\...`），workspace 解析失败连带 LLM client 初始化失败。把 `data\user\.runtime\workspaces.sqlite3` 里两个 workspace 的 `path` 改成实际存在的目录后，问答正常返回（详见 13.7）。
2. **界面显示 0 docs**。连接指针在本地没有文档，Knowledge Center 的 `0 docs` 是正确反映，不是空库。这一点容易被误读成"没接上"，实际检索是通的。
3. **改的是 site-packages**。`pip install --upgrade deeptutor` 会覆盖掉这六处改动。重装后把 `_patch_ai_library/` 里的文件按原路径覆盖回去即可，`_patch_backup/` 是回滚用的原件。
4. **DeepTutor 的 embedding 是 ollama bge-m3**，和我们的 bge-m3 同模型但不同索引。两边向量不通用，走 provider 就绕开了这个问题；如果哪天想让它读我们的 faiss，维度对得上（1024）但归一化与切块口径不同，不能直接混用。
5. **`my 书库`（10 份文档 / 3,384 块）与 ai-library 并存**。它是早前灌进去的一小批，留着当对照；要做正式问答，默认库应该设在 `ai-library-全库` 上（现在已经是默认）。

## 13.6 复跑

```powershell
# 书库侧先起来
cd D:\03-AI\codex\人工智能导论_大作业\ai-library
$env:PORT="5077"; venv\Scripts\python.exe app.py

# DeepTutor 侧
cd D:\AI-Projects\DeepTutor
.\.venv-dt\Scripts\python.exe -m deeptutor_cli start --no-browser
# 后端 8001，前端 3782

# 注册指针（幂等：同名会报已存在）
.\.venv-dt\Scripts\python.exe -m deeptutor_cli kb list
```

注册走 HTTP：

```powershell
$body = '{"name":"ai-library-全库","server_url":"http://127.0.0.1:5077","book":"","top_k":6,"rerank":true}'
Invoke-RestMethod -Uri "http://127.0.0.1:8001/api/knowledge-bases/connect-ai-library" -Method Post `
  -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) -ContentType "application/json"
```

## 13.7 DeepTutor 嵌回检索页

### 13.7.1 为什么是这个方向

上一版把 ai-library 做成了 DeepTutor 里的一个知识库指针：用户在 DeepTutor 的 Knowledge Center 里看到三个库，点进去检索。技术链路通了，但它把入口搬到了对方的地盘，用户在自己的书库页面上检索了 3 秒，还要切一个应用才能问问题。

最终形态是反过来的：检索页还是我们的，用户在 `templates/rag_search.html` 输入问题、看命中列表，然后就地按一个按钮，让 DeepTutor 读同一批块并作答。索引、排序、界面全部留在 ai-library，DeepTutor 只提供"读完之后能问"这一层能力。

### 13.7.2 链路

```
浏览器 /rag 页
  ├─ POST /api/rag_search   → Searcher（BM25 + dense + rerank）→ 命中列表
  └─ POST /api/ask          → subprocess → deeptutor_cli run chat
                                  └─ ai_library provider → 回打 /api/rag_search → 读同一批块 → LLM 作答
```

`/api/ask` 不自己拼 prompt，也不自己找上下文。它只是起一个 DeepTutor 进程，把问题交给那边的 agent，由 agent 自己决定检索几次、怎么组织答案。这样引用编号、章节归属、`versions` 版本标注都沿用 DeepTutor 的既有格式，不需要在两边维护两套 prompt。

### 13.7.3 后端：`POST /api/ask`

入参 `{q, book?}`，出参 `{ok, q, kb, answer, sources[], ms}`。

1. 索引未 ready 直接 503，避免起一个必然拿不到上下文的进程。
2. 命令固定为 `python -m deeptutor_cli run chat <q> --kb <kb> --language zh --format json`，`cwd` 设为 DeepTutor 根目录，超时 300 s，`PYTHONIOENCODING=utf-8`。
3. stdout 是逐行 JSON 事件流，只认三种：`result` 取 `metadata.response`，`sources` 取 `metadata.sources`，`error` 取 `content`。
4. 全程用 `_ask_lock` 串行。两个进程同时跑会抢同一份会话库，第二个往往直接报 workspace 锁冲突。
5. `sources` 裁成 `{book, chapter, page, source}` 再返回，完整 source 对象里有几百字的原文片段，前端用不上。

**限书的坑**：一开始想用 `--config book=<书名>` 传限定条件，实测直接崩——DeepTutor 的 chat config 是 pydantic 严格模型，未声明的键一律 `Extra inputs are not permitted`。正确做法是让 KB 条目自己带 `book` 字段（provider 的 `search` 会读 `entry.get("book")`），所以限书时改写 `kb_config.json` 里一个固定条目 `ai-library-限书` 的 `book` 值，再用 `--kb ai-library-限书` 起进程。固定复用同一个 KB 名字，不会每问一本书就多注册一个库。CLI 每次都是新进程，重新读一遍配置，改写即时生效。

### 13.7.4 前端：检索完就地问

`rag_search.html` 在结果列表上方加了一条 `#askBar`（实心按钮「让 DeepTutor 解读这几条」+ 一行说明），下方是 `#askBox`（`DeepTutor` 标签、耗时与 KB 名、收起按钮、正文、引用 chip）。三个细节：

1. **答案渲染自己写**。不引外部 Markdown 库，`mdLite()` 处理标题、列表、表格、代码块、粗体、分隔线；`$$` 多行公式整块攒起来交给 KaTeX，避免被逐行拆成多个 `<p>` 后公式断掉。
2. **公式用 KaTeX（CDN）**。LLM 的答案里 LaTeX 密度很高，原样显示成 `\boldsymbol{x}_i` 没法读。CDN 拉不到时 `renderMath()` 静默跳过，正文照常显示，不阻塞。
3. **表格切列要避开公式里的 `|`**。核函数表里 `\left| x \right|`、范数符号会被朴素 `split('|')` 切成两半，导致列错位、公式渲染失败。改成扫字符、进入 `$...$` 内部就不切。
4. **换一次检索就收掉旧答案**。`search()` 开头把 `#askBox` 隐藏，避免旧答案配新结果。

### 13.7.5 实测

| 场景 | 输入 | 结果 |
| --- | --- | --- |
| 全库解读 | 「支持向量机的核技巧是什么」 | 20.4–25.6 s，答案 2,689–4,136 字，5–9 个 `##` 小节，引用 8 条（周志华 6.3 p.141/p.142、机器学习实战 6.3 p.109、英文版 6.1 p.143、数学建模 第9章 p.261 等） |
| 限书解读 | 「SVM 的对偶问题怎么推导」+ `book=机器学习-周志华-书签带目录` | 28.4 s，`kb=ai-library-限书`，12 条来源全部落在周志华一本 |
| 公式 | 答案里的对偶问题 `min 1/2 ΣΣ...`、核函数表、Gram 矩阵 | KaTeX 渲染正常，表格三列对齐 |
| 失败路径 | 未就绪时请求 | 503 + `索引未就绪` |

耗时分布：检索 3.5 s 左右，问答 20–29 s。问答的绝大部分是 DeepTutor 起进程 + 一轮检索 + LLM 生成，不是我们的索引慢。

### 13.7.6 边界

1. **串行**。`_ask_lock` 保证同一时刻只有一个问答，第二个请求排队。单用户场景够用，多人同时用会明显卡。
2. **依赖 DeepTutor 的 site-packages 补丁**。`pip install --upgrade deeptutor` 会覆盖 `_patch_ai_library/` 里那六个文件，重装后要覆盖回去，`/api/ask` 才有 KB 可指。
3. **KaTeX 走 CDN**。断网环境下公式退回 LaTeX 原文，其余显示正常。
4. **首字仍有 6–13 s 空窗**。这段时间是 DeepTutor 起进程、载入 workspace、跑第一轮检索，前端只有"正在咨询"一行字。要压下去得让 DeepTutor 常驻（`python -m deeptutor_cli start`）再走它的 HTTP/WS 接口，不再每次都起进程。

## 13.8 流式与多轮追问

### 13.8.1 增量从哪来

先摸了一遍 CLI 的事件流：`--format json` 是 NDJSON 逐行输出，一次问答 1,577 行事件，其中 1,538 行是 `content`，`metadata.trace_kind` 为 `llm_chunk`，`content` 字段就是模型的文本增量（几个字一条）。另外还有 `session`（会话 id）、`sources`（引用块）、`progress`（检索进度）、`result`（最终整段答案）、`done`。

也就是说不需要接 DeepTutor 的 WebSocket：CLI 本身已经在吐 token，只要在中间转发一层。

### 13.8.2 `POST /api/ask_stream`

`subprocess.Popen` 起进程，逐行读 stdout，按事件类型转成 SSE：

| 事件 | 前端动作 |
| --- | --- |
| `sid` | 记下 `unified_...`，供追问复用 |
| `d` | 追加文本，每 70 ms 重渲染一次（带闪烁光标） |
| `src` | 渲染引用 chip（`sources` 事件在首字之前就到，不必等答案） |
| `stage` | 状态行显示"检索 ai-library-全库……" |
| `end` | 用 `result` 的整段答案校正（增量拼接偶尔与最终版有出入），再统一渲染 KaTeX |
| `err` | 报错 |

`Response(stream_with_context(gen()), mimetype="text/event-stream")`，带 `X-Accel-Buffering: no`。锁在生成器内部持有，客户端断开时 `GeneratorExit` 触发 `finally` 释放；超过 300 s 主动 kill。

前端用 `fetch` + `ReadableStream` 读，不用 `EventSource`（它不支持 POST）。

### 13.8.3 追问复用会话

`run chat --session <id>` 能接着上一轮说。实测同一 session 问"那它和多项式核比，什么时候用高斯核更好"，答案开头就是"这个问题我上一轮已经回答过了"，并且直接给出两种核的对照表——上下文确实带上了。

界面上的分工：主按钮「让 DeepTutor 解读这几条」永远新开一轮（`ASID = null`），不让上一次的主题污染新检索；答案区底部的追问框复用当前 `ASID`，`meta` 会标一个"· 追问"。

### 13.8.4 实测

| 场景 | 首字 | 完成 | 结果 |
| --- | --- | --- | --- |
| 全库「支持向量机的核技巧是什么」 | 12.85 s | 26.3 s | 1,229 个增量、2,814 字，7 个 `##`、1 个表格、52 处 KaTeX |
| 追问「和多项式核比什么时候用高斯核」 | 6.54 s | 11.4–17.8 s | 同一 session id，答案开头点明"上一轮已回答"，含两核对照表 |
| 会话建立 | 2.1–4.9 s | — | `session` 事件先于检索进度到达 |

首字比整段等待快了一倍多：原来要等 20 多秒才有第一行字，现在 6–13 s 开始出字，之后的 2,000–4,000 字是连续的。

## 13.9 页内的四个交互细节

### 13.9.1 单块提问

每条命中块的正文下面挂一个「就这条问 DeepTutor」。点它不是把整段原文丢过去——把 600 字原文塞进问题里，agent 会反复检索，实测一次问答拖到 87 秒。改成只带 70 字引文，并写明"控制在 300 字以内，只讲要点"，同样的按钮 16.6 秒返回，答案 318 字。

问题形如：`解释《机器学习-周志华-书签带目录》6.3 p.141 这一段讲的是什么，控制在 300 字以内，只讲要点：<70 字引文>`。

### 13.9.2 引用回跳

`/api/ask` 与 `/api/ask_stream` 的 `sources` 现在带 `id`（块 id）。引用 chip 点一下能滚到对应块并高亮 1.8 秒。

一开始只按块 id 找，8 个引用里只有 1 个能点——DeepTutor 自己会重新检索，它引用的块和页面上这 10 条重合很少。加了一层兜底：块上挂 `data-book` 和 `data-page`，id 对不上就按「书名 + 页码」找；能点的从 1 个升到 2 个。剩下 6 个确实不在当前结果里，用 `title` 提示"这块不在当前结果里"，不做成链接。

中途踩过一个重复 id 的坑：分组容器和组内第一块用了同一个 `id`（`c_<块id>`），`getElementById` 拿到的是容器，`flash` 加在了 `.hit` 上，`querySelectorAll('.text.flash')` 恒为 0。改成块用 `blk_` 前缀，容器保留 `c_`。

### 13.9.3 复制与重答

答案头部加了两个按钮：`复制`（写 `navigator.clipboard`，非安全上下文退回 `execCommand`）、`重答`（用同一个问题重跑，不带上下文）。

### 13.9.4 刷新后恢复上次答案

每次问答结束把 `{q, md, meta, sid, sources, t}` 写进 `localStorage`（键 `ailib_last_ask_v1`）。页面 `ready` 之后读回来，`meta` 标一个「上次 20:57」。刷新页面不会白丢一次 25 秒的问答，追问的 `session` 也一并恢复。

配额满或隐私模式写不进去时静默跳过，不影响主流程。

### 13.9.5 实测

| 项 | 结果 |
| --- | --- |
| 单块提问 | 16.6 s，318 字，10 个块各有入口 |
| 引用回跳 | 点击后 `.text.flash` 计数 1，背景 `rgb(253, 246, 227)`，1.8 s 后自动消失 |
| 可点引用 | 8 条里 2 条能跳（其余不在当前结果） |
| 刷新恢复 | `askBox` 显示、meta 带「上次 20:57」、正文 4,391 字、引用 8 条 |
| localStorage | 写入成功，页面重载后读回一致 |



## 13.10 会话进程：不常驻，但不必每次重开

### 13.10.1 问题在哪

13.8 的写法是每问一次 `Popen` 一个 `python -m deeptutor_cli run chat`。一次问答能成，但每一问都要重新付这段开销：起解释器、`import deeptutor`（pydantic、provider、各种服务）、载入 workspace。单测里这一段是 2.78 s（首次），有缓存之后 1.17 s。

用户的要求是两条同时成立：不要常驻后台，但追问要快、上下文不能断。常驻后端（8001）能解决后者，但违背前者，否掉了。

### 13.10.2 sidecar 的做法

写了一个 `dt_sidecar.py`，作为一个"随用随起、闲着自己走"的会话进程：

1. 进程启动后 `import` 一次 `DeepTutorApp`，`print` 一行 `{"__ailib":"ready"}` 表示可以接活。
2. stdin 收 JSON 行（`{"q","kb","session","language"}`），每行跑一轮；stdout 把 DeepTutor 的 turn 事件原样转发，另加几行控制事件：`sid`、`turn_end`、`error`、`idle_exit`。
3. 空闲超过 `AILIB_SIDECAR_IDLE` 秒（默认 360）自己退出；Flask 退出时 `atexit` 把它关掉。它不监听端口，也不注册服务。

`app.py` 侧用一个 `_DTWorker` 管它：`_alive()`、`_start(book)`、`ask(q, kb, book, session)`、`warm(book)`、`close()`，同一把锁串行。`/api/ask_stream` 从"起 CLI + 逐行解析"改成"往 sidecar 写一行 + 读它的事件"，SSE 协议一个字没动，前端不用改。

### 13.10.3 预热：检索一命中就把进程拉起来

只把进程常驻会更省事，但不能常驻。折中是"用的时候提前一点"：`/api/rag_search` 返回之前调一次 `_warm_dt_async(book)`，起一个 daemon 线程去 `warm`。用户读完 10 条检索结果、决定要不要问，通常要几秒到几十秒，这段时间足够把 1–3 s 的 import 做完。

进程本来就活着（同一本书）时 `ready_for(book)` 直接返回，不会每次都起线程。

### 13.10.4 换书为什么要重启

KB 的 `book` 字段是进程启动时读的，`_bind_scoped_kb` 改的是磁盘上的 `kb_config.json`。同一个进程里改文件不一定立刻生效，与其去猜它什么时候重读，不如换书就重启——换书是低频动作，代价是那一问多 1–3 s。

实测「机器学习-周志华」限书：首字 6.73 s、总 9.27 s，返回的 6 条来源全部落在这本书内。

### 13.10.5 实测

三问连发，同一个 session：

| 场景 | 首字 | 完成 | 字数 |
| --- | --- | --- | --- |
| 检索（触发预热） | — | 3.89 s | 10 条 |
| 首问「核技巧是什么」 | 10.60 s | 12.21 s | 304 |
| 追问「和多项式核有什么不同」 | 2.67 s | 4.64 s | 531 |
| 追问「RBF 核参数怎么选」 | 2.76 s | 6.16 s | 990 |

对比 13.8 的单轮方案：追问首字 6.54 s、完成 11.4–17.8 s。**追问首字快了 2.4 倍，整轮快了约 2.5 倍**，而且字数在涨（304 → 531 → 990），说明上下文是接着的，不是三个孤立问答。

首问没有变快，10.6 s 与之前的 6.27–12.85 s 落在同一区间。那一段是 DeepTutor 自己的检索加首 token，不属于"启动"，sidecar 省不掉。

### 13.10.6 空闲退出踩的坑

第一版用 `await asyncio.wait_for(loop.run_in_executor(None, q.get), timeout=idle)` 做超时读。20 s 空闲该退，结果 40 s 还没退。

原因不在 `wait_for`：`asyncio.run` 收尾时会调 `loop.shutdown_default_executor()`，**等线程池里所有任务结束**。那个 `q.get()` 阻塞在 stdlib 的 `queue.Queue` 上，stdin 没关就永远不返回，于是整个进程挂在那里等一个永远不会结束的线程。

改成 `asyncio.Queue` + 读线程 `loop.call_soon_threadsafe(inbox.put_nowait, line)`：读线程仍是 daemon，但不再占线程池，`asyncio.run` 不会等它。改完 20 s 准时退出，`exit 0`。

### 13.10.7 仍然没解决

1. 首问的 10 s 里，sidecar 只省掉 1–3 s。剩下的是 DeepTutor 内部检索与首 token，除非改它的执行链路，否则压不下去。
2. `_DTWorker` 一把锁，两个人同时问仍然排队。要并发就得池化多个 sidecar，内存会翻倍（实测一个 sidecar 进程常驻 167 MB），暂不做。
3. `/api/ask` 那条非流式路径还是老写法（起单轮 CLI）。前端已经不用它，留着只为兼容。
