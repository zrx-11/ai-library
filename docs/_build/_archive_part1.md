
---

## 十、完整代码档案

本章把九个模块的真实源码逐字收入，供答辩对照、也供后续维护。和前面几章的区别在于：**这一章不解释"应该怎么写"，只呈现"实际写了什么"**。

三点说明：

1. 代码由脚本从源文件直接读取嵌入，**未经手抄**，因此与实际运行的代码完全一致。
2. 行号对应本报告撰写时的版本（`app.py` 631 行、`db.py` 204 行、`books.py` 264 行、`links.py` 607 行、`agent.py` 271 行、`weread.py` 170 行、`fanqie.py` 157 行、`problems.py` 51 行、`agent_dt.py` 105 行；合计 2460 行）。
3. 前端两个模板共 1631 行，只收关键结构段——HTML 全文贴进来对讲解没有增量，页签定义和格式分支已经足够说明问题。

每节的编排统一为：**函数索引表**（行号 + 定义 + 作用）→ **关键函数导读**（为什么这么写）→ **全文代码**。

### 10.1 `app.py`：接口编排层（631 行 / 44 个函数与路由）

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 45 | `cover_path(iid)` | 按条目 id 算出封面缓存文件路径 |
| 54 | `ensure_cover(iid)` | 缺封面时能补就补，补不出来不阻塞 |
| 75 | `ensure_missing_covers()` | 启动后后台批量补封面 |
| 88 | `_bg_index()` | 后台线程重建向量索引 |
| 106 | `no_cache(resp)` | `after_request` 钩子，全站加 `no-store` |
| 114 | `save_upload(fs)` | 上传落地：`uuid4().hex` 重命名，隔离目录 |
| 126 | `index()` | 首页，带埋点参数渲染 |
| 138 | `api_cover(iid)` | 封面字节流 |
| 146 | `read(iid)` | 阅读页，把条目元数据注入模板 |
| 155 | `upload_book()` | 上传书籍 → `books.probe` 判格式 → `db.add_item` |
| 168 | `add_link()` | 收藏链接：分类 → 抓取 → 存档 → 入库 |
| 211 | `add_note()` | 手写笔记入库（`type=note`） |
| 229 | `upload_problem()` | 题目图片 + OCR → 入库（`type=problem`） |
| 249 | `api_deeptutor()` | DeepTutor 桥接接口（函数内延迟导入 `agent_dt`） |
| 267 | `get_file(iid)` | 原文件下载：先查库再拼路径 |
| 278 | `pdf_page(iid, n)` | PDF 单页 PNG（dpi 由 `books` 决定） |
| 287 | `pdf_toc(iid)` | 自动目录 JSON |
| 297 | `text_content(iid)` | TXT/MD 正文 |
| 305 | `docx_content(iid)` | DOCX → HTML（命中缓存直接返回） |
| 314 | `cbz_pages(iid)` | 漫画页数 |
| 322 | `cbz_page(iid, n)` | 漫画单页 |
| 334 | `proxy_video()` | 抖音视频代理（`requests` 流式转发） |
| 350 | `annotate()` | 区域标注：存 PNG + 自动生成一条笔记 |
| 379 | `local_img(path)` | 本地图片服务（路径白名单） |
| 386 | `chat()` | RAG 问答，SSE 流式返回 |
| 410 | `agent_reindex()` | 手动重建索引 |
| 417 | `weread_sync()` | 微信读书书架同步 |
| 454 | `weread_notes()` | 笔记本概览 |
| 464 | `weread_stats()` | 阅读统计 |
| 474 | `weread_book_notes()` | 单本笔记明细 |
| 487 | `get_mount_folders()` | 读取挂载配置 |
| 497 | `api_mount_folders()` | 保存挂载目录 |
| 502 | `save_mount_folders()` | 同上（POST 实现体） |
| 510 | `scan_folders()` | 扫描挂载目录并入库 |
| 520 | `api_categories()` | 分类列表 |
| 525 | `api_add_category()` | 新建分类 |
| 534 | `api_cat_items()` | 分类下的条目 |
| 542 | `api_del_category()` | 删除分类 |
| 548 | `api_cat_add()` | 条目加入分类 |
| 557 | `api_cat_remove()` | 条目移出分类 |
| 567 | `get_settings()` | 读取设置（API Key 等） |
| 579 | `save_settings()` | 保存设置 |
| 589 | `edit_item(iid)` | 编辑条目（标题/标签/正文） |
| 608 | `delete_item(iid)` | 删除条目及其文件 |

#### 关键函数导读

**`save_upload()`（114–125）** — 上传文件不信任原始文件名。用 `uuid4().hex` 加原后缀重命名，落在 `data/` 下的专属目录。这一句决定了后面所有路径都不需要做转义：文件名里不可能出现 `../` 或控制字符。代价是原文件名必须存进数据库，否则用户认不出文件——`db.add_item` 里同时存了 `title` 和 `filename`。

**`get_file()`（267–278）** — 先用 `db.get_item(iid)` 查库拿到路径，再拼 `DATA_DIR`。**不直接接受客户端传来的路径**，这是防目录穿越的关键一行。任何一个"下载原文件"的接口如果接受路径参数，就等着被人读走整个磁盘。

**`chat()`（386–410）** — RAG 问答的唯一出口。它做四件事：取最近 8 条 `history` → `agent.build_context()` 拿检索结果和元数据 → 拼 system prompt（含 6000 字符上下文上限）→ 用 `stream=True` 逐块写 `data: {"chunk": ...}`，最后补一条 `data: {"done": true, "meta": ...}`。前端不需要知道任何检索细节，只要把 `meta` 里的命中条目渲染成"依据"面板。

**`api_deeptutor()`（249–267）** — 注意第 257 行是**函数内**的 `import agent_dt`。放在函数体内而不是文件顶部，是因为 `agent_dt` 会去探测 DeepTutor 的可执行文件是否存在；模块级导入会让"没装 DeepTutor 的机器"在启动时就失败。代价是静态分析看不见这条依赖（架构图里那条虚线边就是这么来的）。

**`proxy_video()`（334–350）** — 抖音的播放地址带 Referer 校验，直接给前端链接会被 403。所以由后端 `requests.get(..., stream=True)` 加 `Referer: https://www.douyin.com/` 转发，再用 `Response(r.raw, direct_passthrough=True)` 直接透传字节流，不落盘、不完整读进内存。这里曾经缺 `import requests`，异常被宽泛的 `except` 吞成 502，报告 7.3 节记录了那次排查。

**`annotate()`（350–379）** — 截图标注存成 PNG 后，**自动写一条 Markdown 笔记入库**。这是刻意的：标注不应该是孤立的图片文件，它必须变成可被检索到的内容，否则 L1/L2 检索永远找不到它。

#### 全文代码

[[CODE:app.py:1:631]]

### 10.2 `db.py`：数据访问层（204 行 / 17 个函数）

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 17 | `conn()` | 建连接，`row_factory=sqlite3.Row`，开外键 |
| 23 | `init_db()` | 建表 + 旧库 `ALTER` 兼容 |
| 70 | `add_item(**kw)` | 新增条目（唯一入口） |
| 82 | `update_item_content(iid, body)` | 只更新正文（抓取回填用） |
| 90 | `find_by_abs_path(p)` | 按绝对路径查重（挂载用） |
| 99 | `list_categories()` | 分类列表 |
| 109 | `add_category(name)` | 新建分类 |
| 117 | `delete_category(cid)` | 删除分类 |
| 125 | `category_items(cid)` | 分类下条目 |
| 134 | `add_to_category(iid, cid)` | 建立关联 |
| 144 | `remove_from_category(iid, cid)` | 解除关联 |
| 152 | `get_item(iid)` | 单条详情 |
| 159 | `list_items(...)` | 列表（支持 type/关键词/分页） |
| 170 | `update_item(iid, **kw)` | 通用更新 |
| 180 | `delete_item(iid)` | 删除 |
| 188 | `get_setting(key)` | 读设置 |
| 195 | `set_setting(key, val)` | 写设置 |

#### 关键函数导读

**`conn()`（17–22）** — 每次调用新建连接、用完即关。没有连接池，因为这是单用户本地应用，并发上限就是浏览器那十几个请求；换成连接池只会引入"连接不释放"的新问题。`row_factory = sqlite3.Row` 让查询结果能按列名取值，避免 `row[3]` 这种魔法下标。

**`init_db()`（23–70）** — 一张 `items` 表装下书、链接、笔记、题目四种类型，靠 `type` 字段区分。这不是偷懒，而是因为四类内容的字段高度重叠（标题、作者、路径、正文、标签、封面），拆成四张表会产生大量重复查询逻辑。旧库升级用 `ALTER TABLE ... ADD COLUMN` 逐列补齐，每一步都先查 `PRAGMA table_info`，因此可以在老数据库上反复执行而不报错。

**`find_by_abs_path()`（90–99）** — 挂载功能的关键。扫描时按绝对路径查重，已存在的条目只更新 `size` 和 `mtime`，不重复插入。这样反复点"扫描"不会把书库撑爆。

#### 全文代码

[[CODE:db.py:1:204]]

### 10.3 `books.py`：六格式解析（264 行 / 13 个函数）

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 26 | `extract_epub(path)` | EPUB 元数据 + 章节清单 |
| 45 | `pdf_page_image(path, n, dpi)` | PDF 单页渲染成 PNG |
| 55 | `epub_cover(path)` | EPUB 封面抽取 |
| 73 | `extract_pdf_cover(path)` | PDF 封面（前 8 页找第一个有内容的页） |
| 98 | `pdf_auto_toc(path)` | 自动生成目录（正则 + 页眉过滤 + 上限） |
| 132 | `pdf_toc(path)` | 优先用内嵌书签，没有则调自动目录 |
| 145 | `probe(path)` | 判格式（扩展名 + 魔数 + 可解析性） |
| 163 | `read_text(path)` | 文本读取：编码探测 + 截断保护 |
| 178 | `docx_to_html(path, name)` | DOCX → HTML（带 md5 缓存） |
| 196 | `cbz_pages(path)` | 漫画页清单（自然排序） |
| 212 | `cbz_page_image(path, n)` | 漫画单页解压 |
| 223 | `mount_supported(path)` | 挂载支持的扩展名判定 |
| 227 | `scan_mount_folders(root, depth)` | 递归扫描 + 深度限制 + 去重 |

#### 关键函数导读

**`probe()`（145–163）** — 不只看扩展名。先看后缀是否在白名单里，再试真实打开一次：能打开才认为格式有效。用户把 `.pdf` 文件改成 `.epub` 的情况很常见，只看后缀会入库一堆打不开的条目。

**`read_text()`（163–178）** — 中文 TXT 可能是 GBK、GB18030、UTF-8 甚至 UTF-16，而且**不同文件可能编码不同**。用 `charset_normalizer.from_bytes(raw).best()` 做统计判断；探测失败回退 UTF-8 加 `errors="replace"`，宁可显示几个乱码字符也不抛异常。超过 40 万字符截断并提示，避免把超大文件整个塞进前端。

**`pdf_auto_toc()`（98–132）** — 扫描版 PDF 没有书签、没有文本层，自动目录是唯一出路。做法是逐行正则匹配章节标题（`第X章/节/讲` 与 `Chapter N`），再用 `Counter` 统计"同一标题出现在多少个不同页码"——出现在 3 个以上不同页的基本可以断定是页眉，直接丢弃。上限采 400 条、输出 300 条，防止把一本书的每一行都当成标题。扫描版（无文本层）返回空列表，前端显示"本书暂无目录"，而不是硬编一个假目录。

**`docx_to_html()`（178–196）** — `mammoth` 转换本身要几百毫秒，所以加了一层文件级缓存：键是 `md5(f"{name}|{size}|{mtime}")`，命中 `data/cache/<key>.html` 就直接返回。用户翻页、刷新不会重复转换。

**`cbz_pages()`（196–212）** — 漫画压缩包里的文件名是 `page1.jpg, page2.jpg, ..., page10.jpg`，按字符串排序会变成 1, 10, 2。用 `re.split(r"(\d+)", s)` 把数字段单独抽出来转 `int` 比较，才是人看到的顺序。同时过滤 `__MACOSX` 与目录项，否则会把 macOS 的元数据文件算成漫画页。

**`scan_mount_folders()`（227–264）** — 递归 `rglob("*")`，但 `max_depth=4`：按 `relative_to(root).parts` 的长度判断。不限制深度的后果是用户挂载一个网盘同步目录时，扫描要跑几分钟。文件缺失时**不删记录**，前端灰显——用户拔了 U 盘不该等于删掉书目。

#### 全文代码

[[CODE:books.py:1:264]]
