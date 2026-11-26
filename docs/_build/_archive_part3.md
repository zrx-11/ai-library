
### 10.7 `fanqie.py`：番茄小说目录接入（157 行 / 5 个函数）

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 20 | `_resolve_changdu(url)` | 还原番茄的 `changdunovel` 短链 |
| 44 | `extract_book_id(url)` | 从各种链接形态里取 `bookId` |
| 56 | `_signed_directory(book_id)` | 生成签名目录请求（ABogus + msToken） |
| 87 | `extract_book(url)` | 取书籍信息 + 章节清单（含 SSR 回退） |
| 147 | `save_book(...)` | 入库为一条 `type=book` 条目 |

#### 关键函数导读

**`_signed_directory()`（56–87）** — 番茄的目录接口要 `a_bogus` 签名。签名算法来自开源库 `f2`：

```python
from f2.utils.abogus import ABogus
ab = ABogus().generate_abogus(f"bookId={book_id}", "")[1]
```

同时还要拼一个 182 位的 `msToken`（`random.choices(ascii_letters + digits + "-_", k=182)`）。URL 里 `a_bogus` 必须 `quote(ab, safe="")` 转义，否则其中的 `+` `/` `=` 会被当成参数分隔符，签名直接失效。

**`extract_book()`（87–147）** — 主路径失败时的回退是这个模块的核心设计。签名请求返回风控页（`None`）时，退到**详情页 SSR**：用正则 `div.chapter-item > a` 抓 `/reader/(\d+)`，从 HTML 里把章节号抠出来。这条路拿到的章节数可能不全，但比"什么都没有"强。

**正文本地化被主动放弃** — 番茄正文需要设备签名 + AES 解密，投入产出比太低。所以这个模块只做**目录 + 跳转**：用户点章节，浏览器打开番茄的页面。这是有意识的取舍，不是没做完——报告 4.7 节写了理由。

#### 全文代码

[[CODE:fanqie.py:1:157]]

### 10.8 `problems.py`：公式 OCR（51 行 / 3 个函数）

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 13 | `_ensure()` | 真正加载 pix2tex 权重（只尝试一次） |
| 31 | `ocr_available()` | 只探测依赖是否可导入 |
| 42 | `ocr_latex(path)` | 图片 → LaTeX |

#### 关键函数导读

**`_ensure()` / `ocr_available()`（13–42）** — 三态设计：`_OCR_STATE` 取 `None`（未探测）/ `True`（可用）/ `False`（不可用）。`ocr_available()` **只探测 import**，不加载权重；只有真正要识别时才 `_ensure()` 加载模型（几百 MB，几秒）。失败后置 `False` 并且**永不再试**——否则每次点"识别"都要白等几秒。

**`ocr_latex()`（42–51）** — 一行必须注意的细节：

```python
img = Image.open(path).convert("RGB")
```

pix2tex 0.1.4 如果直接传路径字符串，内部会走到 `img.copy()` 而上游对象是 `str`，报 `'str' object has no attribute 'copy'`。必须先 `PIL` 打开并转 RGB 再传。这个坑报告 7.2 节记过。

#### 全文代码

[[CODE:problems.py:1:51]]

### 10.9 `agent_dt.py`：DeepTutor 子进程桥（105 行 / 2 个函数）

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 18 | `_parse_ndjson(text)` | 三级解析 DeepTutor 的 NDJSON 输出 |
| 57 | `dt_run(cap, msg, extra)` | 调子进程，拿回答 |

#### 关键函数导读

**`dt_run()`（57–105）** — 调用形态是：

```python
subprocess.run([DT_EXE, "run", cap, msg, "-l", "zh", "--format", "json"],
               cwd=DT_HOME, env={**os.environ, "DEEPTUTOR_HOME": DT_HOME},
               timeout=300)
```

`cwd` 必须切到 `DT_HOME`，因为 DeepTutor 内部大量使用相对路径读自己的配置；`timeout=300` 是上限，解题类请求可能跑几分钟。`capability` 只允许四个值：`chat` / `deep_solve` / `ask_questions` / `mastery_path`，其他值直接拒绝。

**`_parse_ndjson()`（18–57）** — DeepTutor 的输出是逐行 JSON，格式还会随版本变。所以写三级回退：(1) 找 `type == "result"` 的行取 `metadata.response`；(2) 拼接 `type == "content"` 且 `call_role != "narration"` 的分片（跳过旁白）；(3) 从后往前扫任何含 `content` 或 `text` 的行。三级都空才返回失败。

#### 全文代码

[[CODE:agent_dt.py:1:105]]

### 10.10 前端关键段（`index.html` 与 `reader.html`）

两个模板合计 1631 行（`index.html` 913 行 / 53.2 KB，`reader.html` 718 行 / 37 KB）。全文贴进来对讲解没有增量，这里只收两段真正决定结构的部分。

#### 页签导航（`index.html` 230–240）

六个页签不是六张页面，而是同一个页面的六个 `<section>`，靠 `showTab()` 切换 class。这样做的好处是筛选状态、滚动位置、已加载的数据都留在同一个 JS 上下文里，不需要页面间传递；代价是首屏要渲染全部六个 section 的外壳（但内容是懒加载的）。

[[CODE:index.html:230:240]]

#### 按格式分流（`reader.html` 227–270、322–420）

阅读页是"一个模板服务六种格式"。每个分支只做一件事：把对应的渲染器挂上去。EPUB 用 `epub.js` 的 `rendition`，PDF 走 `/api/pdf/<id>/<n>` 拿 PNG 自己拼翻页，CBZ 走 `/api/cbz/...`，XLSX 用 `SheetJS` 转 HTML 表格，DOCX 用后端转好的 HTML 直接塞进容器。

[[CODE:reader.html:227:270]]

[[CODE:reader.html:322:420]]

### 10.11 代码与报告章节的对应关系

| 想查什么 | 章节 |
|---|---|
| 某个功能怎么实现 | 第四章对应小节 → 本章 10.x 全文 |
| 某个算法怎么设计的 | 第五章 → 本章 10.5（检索）/ 10.3（目录）/ 10.8（OCR） |
| 哪些是课程学的、哪些是开源的 | 第六章三层归属表 |
| 遇到过什么坑 | 第七章 |
| 架构关系 | 第三章 + `docs/graph/架构总览.html` |

本章代码与报告正文的引用完全对应：正文里说"见 4.3 节"的地方，在这里都能找到对应函数的完整实现。
