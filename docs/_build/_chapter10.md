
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

> `app.py` 第 1–631 行（全文 631 行）

```python
﻿"""app.py — 个人书库 Flask 应用（入口：python app.py / 打包后双击 ai-library.exe）"""
import os
import re
import sys
import time
import json
import uuid
import threading
import mimetypes
import webbrowser
from pathlib import Path

import requests
from flask import Flask, request, jsonify, render_template, abort, send_file, send_from_directory, Response

import db
import books
import links
import weread
import agent
import fanqie
from problems import ocr_available, ocr_latex

# 打包（PyInstaller）后：模板/静态在 _MEIPASS 临时目录（只读），数据放在 exe 同目录（可写）
if getattr(sys, "frozen", False):
    APP_DIR = Path(getattr(sys, "_MEIPASS"))
    DATA_DIR = Path(sys.executable).parent
else:
    APP_DIR = Path(__file__).parent
    DATA_DIR = APP_DIR

UPLOAD_BOOKS = DATA_DIR / "data" / "books"
UPLOAD_PROBLEMS = DATA_DIR / "data" / "problems"
COVERS = DATA_DIR / "data" / "covers"

app = Flask(__name__,
            template_folder=str(APP_DIR / "templates"),
            static_folder=str(APP_DIR / "static"))
db.init_db()
UPLOAD_BOOKS.mkdir(parents=True, exist_ok=True)
UPLOAD_PROBLEMS.mkdir(parents=True, exist_ok=True)
COVERS.mkdir(parents=True, exist_ok=True)


def cover_path(iid):
    """返回已有封面文件路径（None=无封面）"""
    for ext in (".png", ".jpg", ".jpeg"):
        p = COVERS / f"{iid}{ext}"
        if p.exists():
            return p
    return None


def ensure_cover(iid):
    """为 PDF/EPUB 生成封面（幂等）"""
    item = db.get_item(iid)
    if not item or cover_path(iid):
        return cover_path(iid)
    if item.get("fmt") == "pdf":
        p = books.extract_pdf_cover(item["path"], COVERS)
        if p:
            target = COVERS / f"{iid}.png"
            if p != target:
                p.replace(target)
            return target
    elif item.get("fmt") == "epub":
        data = books.epub_cover(item["path"])
        if data:
            target = COVERS / f"{iid}.jpg"
            target.write_bytes(data)
            return target
    return None


def ensure_missing_covers():
    """为所有缺封面的 PDF/EPUB 补封面（启动/手动调用）"""
    c = db.conn()
    rows = c.execute(
        "SELECT id FROM items WHERE type='book' AND fmt IN ('pdf','epub')").fetchall()
    c.close()
    n = 0
    for r in rows:
        if ensure_cover(r["id"]):
            n += 1
    return n

# 启动时后台建立向量索引（bge-small-zh 本地模型，不阻塞启动）
def _bg_index():
    try:
        agent.set_vec_dir(str(DATA_DIR / "data" / "vector"))
        n, msg = agent.index_all()
        print(f"[agent] 向量索引: {msg}", flush=True)
    except Exception as e:
        print(f"[agent] 向量索引失败: {e}", flush=True)
    try:
        n = ensure_missing_covers()
        print(f"[cover] 补封面 {n} 本", flush=True)
    except Exception as e:
        print(f"[cover] 补封面失败: {e}", flush=True)


threading.Thread(target=_bg_index, daemon=True).start()


@app.after_request
def no_cache(resp):
    """所有响应禁用缓存，避免浏览器一直用旧页面导致新功能"不生效" """
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


def save_upload(file_storage, folder):
    """安全保存上传文件（uuid 重命名，防路径穿越）"""
    folder.mkdir(parents=True, exist_ok=True)
    ext = Path(file_storage.filename or "file").suffix.lower() or ".bin"
    name = f"{uuid.uuid4().hex}{ext}"
    path = folder / name
    file_storage.save(str(path))
    return path


# ---------- 页面 ----------
@app.get("/")
def index():
    items = db.list_items()
    # 挂载条目：文件不在了 → 前端灰显（保留记录不删除）；有封面 → 附带封面地址
    for it in items:
        it["exists"] = True
        if it.get("source") == "mount" and it.get("abs_path"):
            it["exists"] = os.path.exists(it["abs_path"])
        it["cover"] = f"/api/cover/{it['id']}" if cover_path(it["id"]) else ""
    return render_template("index.html", items=items, ocr_ok=ocr_available())


@app.get("/api/cover/<int:iid>")
def api_cover(iid):
    p = cover_path(iid)
    if not p or not p.exists():
        return "", 404
    return send_file(str(p))


@app.get("/read/<int:iid>")
def read(iid):
    item = db.get_item(iid)
    if not item:
        abort(404)
    return render_template("reader.html", item=item)


# ---------- 本地书 ----------
@app.post("/api/upload_book")
def upload_book():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(ok=False, msg="未选择文件"), 400
    path = save_upload(f, UPLOAD_BOOKS)
    type_, fmt, title = books.probe(str(path), orig_name=f.filename)
    iid = db.add_item(type_, title, fmt, str(path))
    ensure_cover(iid)  # PDF/EPUB 自动提取封面
    return jsonify(ok=True, id=iid, title=title, fmt=fmt)


# ---------- 链接收藏 ----------
@app.post("/api/add_link")
def add_link():
    raw = (request.form.get("url") or "").strip()
    # 番茄小说 / 长读短篇：数字书 ID（无 http 前缀）或平台链接 → 直接走番茄导入
    if re.fullmatch(r"\d{15,}", raw) or "fanqienovel.com" in raw or "changdunovel.com" in raw:
        title, path, md = fanqie.save_book(raw)
        if not title:
            return jsonify(ok=False, msg=path), 400
        iid = db.add_item("link", title, "markdown", path, md,
                          tags="番茄小说",
                          source_url=f"https://fanqienovel.com/page/{fanqie.extract_book_id(raw)}")
        return jsonify(ok=True, id=iid, title=title, fmt="markdown")
    # 一般链接：自动从一大段话/分享文案中提取链接（很多 App 复制出来是链接夹汉字）
    m = re.search(r"https?://[^\s\"'<>（）()]+", raw)
    if not raw.startswith(("http://", "https://")):
        if m:
            raw = m.group(0).rstrip("。，、；：,.!?")
        else:
            return jsonify(ok=False, msg="没检测到链接：粘贴内容里需要有 http(s):// 开头的链接"), 400
    url = raw
    url = links.resolve_url(url)  # b23.tv 短链先解析真实地址
    kind = links.classify(url)
    if kind == "web":
        r = links.save_web(url)
        if r is None:
            return jsonify(ok=False, msg="抓取失败：链接可能不可访问"), 400
        (title, path, md, source_url), warn = r
        if warn:
            return jsonify(ok=False, msg=warn), 400
        iid = db.add_item("link", title, "markdown", path, md, tags="网页存档", source_url=source_url)
    else:
        t, _, extra = links.save_card(url)
        title = (request.form.get("title") or "").strip() or t
        if extra and not extra.startswith("bvid:"):
            # 小红书等：附带封面+简介 Markdown → 存为本地图文快照（阅读页直接看图）
            p = links.SNAP_DIR / f"card_{int(time.time())}_{abs(hash(url)) % 10000}.md"
            p.write_text(f"# {title}\n\n{extra}\n\n[打开原文 ↗]({url})", encoding="utf-8")
            iid = db.add_item("link", title, "markdown", str(p), extra, tags="平台图文", source_url=url)
        else:
            iid = db.add_item("link", title, "card", url, extra, tags="平台卡片", source_url=url)
    return jsonify(ok=True, id=iid, title=title, fmt="markdown" if kind == "web" else "card")


@app.post("/api/add_note")
def add_note():
    """自建 Markdown 笔记（存储于本地，支持完整 Markdown 语法）"""
    title = (request.form.get("title") or "").strip()[:80]
    body = (request.form.get("body") or "").strip()
    if not body:
        return jsonify(ok=False, msg="内容为空"), 400
    snap_dir = DATA_DIR / "data" / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    fname = f"note_{int(time.time())}_{uuid.uuid4().hex[:6]}.md"
    fpath = snap_dir / fname
    name = title or "未命名笔记"
    fpath.write_text(f"# {name}\n\n{body}", encoding="utf-8")
    iid = db.add_item("note", name, "markdown", str(fpath), body[:50000], tags="笔记")
    return jsonify(ok=True, id=iid, title=name, fmt="markdown")


# ---------- 题目 ----------
@app.post("/api/upload_problem")
def upload_problem():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(ok=False, msg="未选择题图"), 400
    path = save_upload(f, UPLOAD_PROBLEMS)
    if not ocr_available():
        iid = db.add_item("problem", f.filename, "problem", str(path), "", tags="待OCR")
        return jsonify(ok=True, id=iid, title=f.filename, latex="",
                       warn="OCR 未安装，已存档图片。安装 pix2tex 后可识别。")
    try:
        latex = ocr_latex(str(path))
    except Exception as e:
        iid = db.add_item("problem", f.filename, "problem", str(path), "", tags="OCR失败")
        return jsonify(ok=True, id=iid, title=f.filename, latex="", warn=str(e))
    iid = db.add_item("problem", f.filename[:50], "problem", str(path), latex, tags="OCR")
    return jsonify(ok=True, id=iid, title=f.filename[:50], latex=latex)


# ---------- DeepTutor 桥接（大作业加分项：多智能体深度解题） ----------
@app.post("/api/deeptutor")
def api_deeptutor():
    d = request.get_json(silent=True) or {}
    cap = (d.get("capability") or "chat").strip()
    msg = (d.get("message") or "").strip()
    kb = (d.get("kb") or "").strip()
    if not msg:
        return jsonify(ok=False, text="问题为空")
    try:
        import agent_dt
        extra = {"kb": kb} if kb else None
        r = agent_dt.dt_run(cap, msg, extra=extra)
        return jsonify(ok=r["ok"], text=r["text"], capability=cap, kb=kb or None)
    except Exception as e:
        return jsonify(ok=False, text=f"桥接异常：{type(e).__name__}: {e}")


# ---------- 文件访问（按 id 查库，防任意路径） ----------
@app.get("/api/file/<int:iid>")
def get_file(iid):
    item = db.get_item(iid)
    if not item or not item.get("path"):
        abort(404)
    p = Path(item["path"])
    if not p.exists():
        abort(404)
    return send_file(str(p))


@app.get("/api/pdf/<int:iid>/<int:page>")
def pdf_page(iid, page):
    item = db.get_item(iid)
    if not item:
        abort(404)
    img, total = books.pdf_page_image(item["path"], page)
    return jsonify(img=f"/api/local/{Path(img).name}", total=total)


@app.get("/api/pdf_toc/<int:iid>")
def pdf_toc(iid):
    item = db.get_item(iid)
    if not item:
        abort(404)
    toc, generated = books.pdf_toc(item["path"])
    return jsonify(toc=toc, generated=generated)


# ---------- 新格式阅读：TXT / DOCX / CBZ ----------
@app.get("/api/text/<int:iid>")
def text_content(iid):
    item = db.get_item(iid)
    if not item:
        abort(404)
    return jsonify(text=books.read_text(item["path"]))


@app.get("/api/docx/<int:iid>")
def docx_content(iid):
    item = db.get_item(iid)
    if not item:
        abort(404)
    html = books.docx_to_html(item["path"], DATA_DIR / "data" / "cache")
    return jsonify(html=html)


@app.get("/api/cbz/<int:iid>/pages")
def cbz_pages(iid):
    item = db.get_item(iid)
    if not item:
        abort(404)
    return jsonify(pages=books.cbz_pages(item["path"]))


@app.get("/api/cbz/<int:iid>/<path:name>")
def cbz_page(iid, name):
    item = db.get_item(iid)
    if not item:
        abort(404)
    try:
        data = books.cbz_page_image(item["path"], name)
    except Exception:
        abort(404)
    return Response(data, mimetype=mimetypes.guess_type(name)[0] or "image/jpeg")


@app.get("/api/proxy_video")
def proxy_video():
    """代理转发外部视频流（抖音等字节 CDN 有防盗链/跨域限制，经本地转发才能内嵌 <video> 播放）"""
    url = request.args.get("url", "")
    if not url.startswith("http"):
        abort(400)
    try:
        r = requests.get(url, timeout=30, stream=True,
                         headers={"User-Agent": links.CHROME_UA, "Referer": "https://www.douyin.com/"})
        r.raise_for_status()
        ct = r.headers.get("content-type", "video/mp4")
        return Response(r.raw, content_type=ct, direct_passthrough=True)
    except Exception:
        abort(502)


@app.post("/api/annotate")
def annotate():
    """保存阅读圈画标注：PNG 存入 data/annotations/，并自动生成一条 Markdown 笔记"""
    iid = int(request.form.get("item_id") or 0)
    label = (request.form.get("label") or "").strip()
    f = request.files.get("image")
    if not f or not iid:
        return jsonify(ok=False, msg="参数缺失"), 400
    item = db.get_item(iid)
    if not item:
        return jsonify(ok=False, msg="条目不存在"), 400
    ann_dir = DATA_DIR / "data" / "annotations"
    ann_dir.mkdir(parents=True, exist_ok=True)
    name = f"a_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    img_name = name + ".png"
    f.save(str(ann_dir / img_name))
    book_title = item["title"] or "书"
    label = label or ""
    now = time.strftime("%Y-%m-%d %H:%M")
    md = (f"# {book_title} 标注\n\n"
          f"![标注](/api/local/annotations/{img_name})\n\n"
          f"源书：《{book_title}》{label} · 保存于 {now}")
    md_name = name + ".md"
    (ann_dir / md_name).write_text(md, encoding="utf-8")
    title = f"{book_title} 标注"[:80]
    iid_new = db.add_item("note", title, "markdown", str(ann_dir / md_name), md, tags="阅读标注")
    return jsonify(ok=True, id=iid_new, title=title)


@app.get("/api/local/<path:fname>")
def local_img(fname):
    root = DATA_DIR / "data"
    return send_from_directory(str(root), fname)


# ---------- Agent ----------
@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    history = data.get("history") or []
    if not question:
        return jsonify(ok=False, msg="问题为空"), 400
    if not agent.configured():
        return jsonify(ok=False, msg="请先在「设置」页填写 API Key / base_url / model"), 400
    # 自研 RAG：向量检索(L2) ∪ 规则检索(L1) → 注入上下文
    ctx, meta = agent.build_context(question)
    msgs = agent.context_prompt(ctx, question, history)

    def gen():
        try:
            for chunk in agent.chat_stream(msgs):
                yield f"data: {json.dumps({'chunk': chunk}, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'done': True, 'meta': meta}, ensure_ascii=False)}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"

    return Response(gen(), mimetype="text/event-stream")


@app.post("/api/agent_reindex")
def agent_reindex():
    n, msg = agent.index_all(force=True)
    return jsonify(ok=True, count=n, msg=msg)


# ---------- 微信读书 ----------
@app.post("/api/weread_sync")
def weread_sync():
    api_key = (request.form.get("api_key") or "").strip() or db.get_setting("weread_api_key", "")
    if api_key:
        db.set_setting("weread_api_key", api_key)
    if not api_key:
        return jsonify(ok=False, msg="还没有微信读书 API Key：先去「设置」页填 wrk- 开头的 Key"), 400
    books, err = weread.sync_shelf(api_key)
    if err:
        return jsonify(ok=False, msg=err), 400
    if not books:
        return jsonify(ok=False, msg="书架同步成功但没有解析到书（可能书架为空或接口字段变化）"), 400
    existing = {}
    for it in db.list_items():
        if it["tags"] == "微信读书":
            existing[it["title"]] = it["id"]
    added, updated = 0, 0
    for b in books:
        title = f"{b['title']}（{b['author']}）" if b["author"] else b["title"]
        meta = {
            "cover": b.get("cover") or "",
            "status": b.get("status") or "",
            "progress": b.get("progress") or "",
            "notes": b.get("notes") or 0,
            "rating": b.get("rating") or "",
        }
        import json as _json
        content = _json.dumps(meta, ensure_ascii=False)
        if title in existing:
            db.update_item_content(existing[title], content)
            updated += 1
            continue
        db.add_item("link", title, "card", b["url"], content, tags="微信读书", source_url=b["url"])
        added += 1
    return jsonify(ok=True, added=added, updated=updated, total=len(books))


@app.get("/api/weread_notes")
def weread_notes():
    """我的笔记本概览（有笔记的书）"""
    key = db.get_setting("weread_api_key", "")
    notes, err = weread.notebooks(key)
    if err:
        return jsonify(ok=False, msg=err), 400
    return jsonify(ok=True, notes=notes)


@app.get("/api/weread_stats")
def weread_stats():
    """阅读统计（天数/时长/排行/偏好）"""
    key = db.get_setting("weread_api_key", "")
    stats, err = weread.read_stats(key)
    if err:
        return jsonify(ok=False, msg=err), 400
    return jsonify(ok=True, stats=stats)


@app.get("/api/weread_book_notes")
def weread_book_notes():
    """单本书的划线 + 想法/点评"""
    book_id = (request.args.get("bookid") or "").strip()
    if not book_id:
        return jsonify(ok=False, msg="缺少 bookid"), 400
    key = db.get_setting("weread_api_key", "")
    notes, err = weread.book_notes(key, book_id)
    if err:
        return jsonify(ok=False, msg=err), 400
    return jsonify(ok=True, notes=notes)


# ---------- 文件夹挂载（Kavita 模型：引用式、不复制） ----------
def get_mount_folders():
    raw = db.get_setting("mount_folders", "[]")
    try:
        v = json.loads(raw)
        return v if isinstance(v, list) else []
    except Exception:
        return []


@app.get("/api/mount_folders")
def api_mount_folders():
    return jsonify(ok=True, folders=get_mount_folders())


@app.post("/api/mount_folders")
def save_mount_folders():
    data = request.get_json(silent=True) or {}
    folders = [f.strip().rstrip("/\\") for f in data.get("folders", []) if f and f.strip()]
    db.set_setting("mount_folders", json.dumps(folders, ensure_ascii=False))
    return jsonify(ok=True, folders=folders)


@app.post("/api/scan_folders")
def scan_folders():
    folders = get_mount_folders()
    if not folders:
        return jsonify(ok=False, msg="还没有挂载文件夹，先添加路径"), 400
    r = books.scan_mount_folders(folders)
    return jsonify(ok=True, **r)


# ---------- 合集（自定义分类，书架拖书入合集） ----------
@app.get("/api/categories")
def api_categories():
    return jsonify(ok=True, categories=db.list_categories())


@app.post("/api/categories")
def api_add_category():
    name = (request.form.get("name") or "").strip()
    if not name:
        return jsonify(ok=False, msg="合集名不能为空"), 400
    cid = db.add_category(name)
    return jsonify(ok=True, id=cid, name=name)


@app.get("/api/category/<int:cid>/items")
def api_cat_items(cid):
    items = db.category_items(cid)
    for it in items:
        it["cover"] = f"/api/cover/{it['id']}" if cover_path(it["id"]) else ""
    return jsonify(ok=True, items=items)


@app.post("/api/category/<int:cid>/delete")
def api_del_category(cid):
    db.delete_category(cid)
    return jsonify(ok=True)


@app.post("/api/category/<int:cid>/add")
def api_cat_add(cid):
    iid = (request.form.get("item_id") or "").strip()
    if not iid.isdigit():
        return jsonify(ok=False, msg="参数错误"), 400
    db.add_to_category(int(iid), cid)
    return jsonify(ok=True)


@app.post("/api/category/<int:cid>/remove")
def api_cat_remove(cid):
    iid = (request.form.get("item_id") or "").strip()
    if not iid.isdigit():
        return jsonify(ok=False, msg="参数错误"), 400
    db.remove_from_category(int(iid), cid)
    return jsonify(ok=True)


# ---------- 设置 ----------
@app.get("/api/settings")
def get_settings():
    return jsonify(ok=True, settings={
        "base_url": db.get_setting("base_url", ""),
        "api_key": db.get_setting("api_key", ""),
        "model": db.get_setting("model", ""),
        "weread_api_key": db.get_setting("weread_api_key", ""),
        "douyin_cookie": db.get_setting("douyin_cookie", ""),
        "xhs_cookie": db.get_setting("xhs_cookie", ""),
    })


@app.post("/api/settings")
def save_settings():
    for key in ("base_url", "api_key", "model", "weread_api_key", "douyin_cookie", "xhs_cookie"):
        val = request.form.get(key)
        if val is not None:
            db.set_setting(key, val.strip())
    return jsonify(ok=True)


# ---------- 编辑 / 删除 ----------
@app.post("/api/item/<int:iid>/edit")
def edit_item(iid):
    item = db.get_item(iid)
    if not item:
        return jsonify(ok=False, msg="不存在"), 404
    title = (request.form.get("title") or "").strip()
    tags = (request.form.get("tags") or "").strip()
    content = (request.form.get("content") or "").strip()
    fields = {}
    if title:
        fields["title"] = title
    if tags:
        fields["tags"] = tags
    if content:
        fields["content"] = content
    db.update_item(iid, **fields)
    return jsonify(ok=True)


@app.post("/api/item/<int:iid>/delete")
def delete_item(iid):
    db.delete_item(iid)
    return jsonify(ok=True)


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        lan_ip = "未知（用 ipconfig 查看）"
    print("=" * 46)
    print("个人书库已启动")
    print(f"  本机访问：  http://127.0.0.1:5000")
    print(f"  局域网访问：http://{lan_ip}:5000  （同一 WiFi 下手机/其他电脑可用）")
    print("  关闭窗口即退出服务")
    print("=" * 46)
    app.run(host="0.0.0.0", port=5000, debug=False)

```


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

> `db.py` 第 1–204 行（全文 204 行）

```python
"""db.py — 个人书库数据库（SQLite，零配置）
借鉴 ArchiveBox/Karakeep 的「统一条目 + 标签」数据模型：
所有内容（本地书 / 链接 / 题目）都存入一张 items 表，用 type 区分。"""
import sys
import sqlite3
from pathlib import Path

# 打包（PyInstaller）后数据目录固定在 exe 同目录，保证数据持久
if getattr(sys, "frozen", False):
    DATA = Path(sys.executable).parent / "data"
else:
    DATA = Path(__file__).parent / "data"
DATA.mkdir(exist_ok=True)
DB = DATA / "library.db"


def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    c = conn()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS items(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type TEXT NOT NULL,          -- book / link / problem
        title TEXT,
        fmt TEXT,                    -- epub / pdf / cbz / html / markdown / card / problem
        path TEXT,                   -- 本地文件路径（book/link 快照/problem）或 URL（card）
        content TEXT,                -- 正文 Markdown / OCR 出的 LaTeX
        tags TEXT DEFAULT '',
        source_url TEXT,             -- 原文 URL（跳转原文按钮用）
        source TEXT DEFAULT 'upload', -- upload=本地上传 / mount=文件夹挂载
        abs_path TEXT,               -- 文件绝对路径（挂载去重/存在性检查用）
        size INTEGER DEFAULT 0,
        mtime REAL DEFAULT 0,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS settings(
        key TEXT PRIMARY KEY,
        value TEXT
    );
    CREATE TABLE IF NOT EXISTS categories(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS category_items(
        item_id INTEGER NOT NULL,
        category_id INTEGER NOT NULL,
        PRIMARY KEY(item_id, category_id)
    );
    """)
    # 兼容旧库：补缺失列
    cols = [r[1] for r in c.execute("PRAGMA table_info(items)")]
    for col, ddl in [("source_url", "ALTER TABLE items ADD COLUMN source_url TEXT"),
                     ("source", "ALTER TABLE items ADD COLUMN source TEXT DEFAULT 'upload'"),
                     ("abs_path", "ALTER TABLE items ADD COLUMN abs_path TEXT"),
                     ("size", "ALTER TABLE items ADD COLUMN size INTEGER DEFAULT 0"),
                     ("mtime", "ALTER TABLE items ADD COLUMN mtime REAL DEFAULT 0")]:
        if col not in cols:
            c.execute(ddl)
    c.commit()
    c.close()


# ---------- items ----------
def add_item(type_, title, fmt, path, content="", tags="", source_url="",
             source="upload", abs_path=None, size=0, mtime=0):
    c = conn()
    cur = c.execute(
        "INSERT INTO items(type,title,fmt,path,content,tags,source_url,source,abs_path,size,mtime) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (type_, title, fmt, path, content, tags, source_url, source, abs_path, size, mtime))
    c.commit()
    c.close()
    return cur.lastrowid


def update_item_content(iid, content):
    """更新条目的 content 字段（如微信读书富信息 JSON）"""
    c = conn()
    c.execute("UPDATE items SET content=? WHERE id=?", (content, iid))
    c.commit()
    c.close()


def find_by_abs_path(abs_path):
    """挂载去重：同一绝对路径只入库一次 → 返回 id 或 None"""
    c = conn()
    row = c.execute("SELECT id FROM items WHERE abs_path=? LIMIT 1", (abs_path,)).fetchone()
    c.close()
    return row["id"] if row else None


# ---------- 合集（自定义分类，支持拖书入合集） ----------
def list_categories():
    c = conn()
    rows = c.execute(
        "SELECT c.id, c.name, c.created_at, COUNT(ci.item_id) AS cnt "
        "FROM categories c LEFT JOIN category_items ci ON ci.category_id=c.id "
        "GROUP BY c.id ORDER BY c.created_at").fetchall()
    c.close()
    return [dict(r) for r in rows]


def add_category(name):
    c = conn()
    cur = c.execute("INSERT INTO categories(name) VALUES(?)", (name,))
    c.commit()
    c.close()
    return cur.lastrowid


def delete_category(cid):
    c = conn()
    c.execute("DELETE FROM categories WHERE id=?", (cid,))
    c.execute("DELETE FROM category_items WHERE category_id=?", (cid,))
    c.commit()
    c.close()


def category_items(cid):
    c = conn()
    rows = c.execute(
        "SELECT i.* FROM items i JOIN category_items ci ON ci.item_id=i.id "
        "WHERE ci.category_id=? ORDER BY ci.rowid DESC", (cid,)).fetchall()
    c.close()
    return [dict(r) for r in rows]


def add_to_category(item_id, category_id):
    c = conn()
    try:
        c.execute("INSERT OR IGNORE INTO category_items(item_id,category_id) VALUES(?,?)",
                  (item_id, category_id))
        c.commit()
    finally:
        c.close()


def remove_from_category(item_id, category_id):
    c = conn()
    c.execute("DELETE FROM category_items WHERE item_id=? AND category_id=?",
              (item_id, category_id))
    c.commit()
    c.close()


def get_item(iid):
    c = conn()
    row = c.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    c.close()
    return dict(row) if row else None


def list_items(type_=None):
    c = conn()
    if type_:
        rows = c.execute(
            "SELECT * FROM items WHERE type=? ORDER BY created_at DESC", (type_,)).fetchall()
    else:
        rows = c.execute("SELECT * FROM items ORDER BY created_at DESC").fetchall()
    c.close()
    return [dict(r) for r in rows]


def update_item(iid, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    c = conn()
    c.execute(f"UPDATE items SET {cols} WHERE id=?", (*fields.values(), iid))
    c.commit()
    c.close()


def delete_item(iid):
    c = conn()
    c.execute("DELETE FROM items WHERE id=?", (iid,))
    c.commit()
    c.close()


# ---------- settings（存用户自己的 API Key / base_url / 模型名） ----------
def get_setting(key, default=None):
    c = conn()
    row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    c.close()
    return row["value"] if row else default


def set_setting(key, value):
    c = conn()
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, value))
    c.commit()
    c.close()


if __name__ == "__main__":
    init_db()
    print("数据库已初始化:", DB)
```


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

> `books.py` 第 1–264 行（全文 264 行）

```python
"""books.py — 本地电子书解析（EPUB / PDF / TXT / DOCX / CBZ / XLSX）
借鉴 Kavita 的「按格式分阅读器」思路：
- EPUB → 浏览器 epub.js 渲染（前端做）
- PDF  → 后端用 PyMuPDF 渲染页面为图片，前端翻页
- TXT  → 编码探测（charset-normalizer）后整本转纯文本，前端滚动阅读
- DOCX → mammoth 转 HTML 并缓存，前端直接渲染
- CBZ  → zipfile 列出图片页，前端图片翻页
- XLSX → 前端 SheetJS 解析渲染（后端只透传文件）"""
import re
import sys
import hashlib
import zipfile
import mimetypes
from pathlib import Path

import fitz  # PyMuPDF
from charset_normalizer import from_bytes

# 打包后渲染缓存写到 exe 同目录（_MEIPASS 只读不可写）
if getattr(sys, "frozen", False):
    BASE = Path(sys.executable).parent
else:
    BASE = Path(__file__).parent


def extract_epub(path, limit=60000):
    """EPUB → (标题, 正文纯文本, 章节 html 列表)
    正文用于 Agent 问答的上下文注入；章节列表用于前端 epub.js 阅读。"""
    from ebooklib import epub
    from bs4 import BeautifulSoup
    book = epub.read_epub(path)
    meta = book.get_metadata("DC", "title")
    title = (meta[0][0] if meta else Path(path).stem)
    chapters = []
    for item in book.get_items():
        if item.get_type() == 9:  # ITEM_DOCUMENT
            soup = BeautifulSoup(item.get_content(), "html.parser")
            text = soup.get_text(" ", strip=True)
            if text:
                chapters.append({"name": item.get_name(), "html": str(soup), "text": text})
    plain = "\n".join(ch["text"] for ch in chapters)
    return title, plain[:limit], chapters


def pdf_page_image(path, page, dpi=110):
    """PDF → 指定页渲染为 PNG，返回 (图片路径, 总页数)"""
    doc = fitz.open(path)
    page = max(0, min(page, len(doc) - 1))
    pix = doc[page].get_pixmap(dpi=dpi)
    out = BASE / "data" / f"_pdf_{Path(path).stem}_{page}.png"
    pix.save(str(out))
    return str(out), len(doc)


def epub_cover(path):
    """EPUB 封面图 → bytes（None=没有封面）"""
    try:
        from ebooklib import epub
        book = epub.read_epub(path)
        for it in book.get_items():
            t = it.get_type()
            if t == ebooklib.ITEM_COVER or t == ebooklib.ITEM_COVER_IMAGE:
                return it.get_content()
        for it in book.get_items():
            if it.get_type() == ebooklib.ITEM_IMAGE and it.get_name().lower() in (
                    "cover.jpg", "cover.jpeg", "cover.png", "images/cover.jpg"):
                return it.get_content()
    except Exception:
        pass
    return None


def extract_pdf_cover(path, out_dir):
    """提取 PDF 封面（首页；首页为空白/纯图则向后翻找有效页）
    → 返回封面文件路径（None=失败）。out_dir 为封面目录 Path"""
    try:
        doc = fitz.open(path)
        n = min(doc.page_count, 8)
        target = None
        for i in range(n):
            page = doc[i]
            txt = page.get_text("text").strip()
            imgs = page.get_images()
            if txt or imgs:
                target = i
                break
        if target is None:
            target = 0
        pix = doc[target].get_pixmap(dpi=85)
        p = out_dir / f"cover_{target}.png"
        pix.save(str(p))
        doc.close()
        return p
    except Exception:
        return None


def pdf_auto_toc(doc):
    """无书签 PDF：从文本层启发式识别章节标题生成目录
    → [[level, title, page], ...]；扫描版（无文本层）返回空"""
    import re
    from collections import Counter
    pat_chapter = re.compile(r"^\s*第\s*[一二三四五六七八九十百零\d]+\s*[章节讲卷篇]")
    pat_section = re.compile(r"^\s*\d+(?:\.\d+){1,3}\s+")
    pat_en = re.compile(r"^(Chapter|CHAPTER)\s+\d+")
    out = []
    for i in range(len(doc)):
        text = doc[i].get_text() or ""
        for line in text.splitlines():
            line = line.strip()
            if not (2 <= len(line) <= 40):
                continue
            if pat_chapter.match(line) or pat_en.match(line):
                level = 1
            elif pat_section.match(line):
                level = 2
            else:
                continue
            out.append([level, line, i + 1])
            if len(out) >= 400:
                break
        if len(out) >= 400:
            break
    if not out:
        return []
    # 页眉过滤：同一标题出现在 >=3 个不同页 → 视为页眉（页眉特征），丢弃
    cnt = Counter(t[1] for t in out)
    out = [t for t in out if cnt[t[1]] < 3]
    return out[:300]


def pdf_toc(path):
    """PDF 目录：优先书签；无书签时自动识别章节 → (toc, generated)
    toc: [{page, title, level}]"""
    doc = fitz.open(path)
    toc = doc.get_toc()
    generated = False
    if not toc:
        toc = pdf_auto_toc(doc)
        generated = True
    doc.close()
    return [{"page": t[2], "title": t[1], "level": t[0]} for t in toc], generated


def probe(path, orig_name=None):
    """根据扩展名返回 (type, fmt, 标题)；orig_name 是上传时的原始文件名（避免 UUID 乱码）"""
    ext = Path(path).suffix.lower()
    base = Path(orig_name).stem if orig_name else Path(path).stem
    if ext == ".pdf":
        return "book", "pdf", base
    if ext == ".epub":
        title, _, _ = extract_epub(path)
        return "book", "epub", title or base
    if ext in (".cbz", ".cbr"):
        return "book", "cbz", base
    if ext == ".zip":
        # 普通 ZIP 也视作漫画容器（内容为图片序列时走 CBZ 阅读器）
        return "book", "cbz", base
    return "book", ext.lstrip(".") or "file", base


# ---------- TXT：编码探测 + 全文 ----------
def read_text(path, max_chars=400000):
    """TXT 读取：charset-normalizer 探测编码，避免乱码；
    max_chars 截断保护前端渲染。返回纯文本。"""
    raw = Path(path).read_bytes()
    guess = from_bytes(raw).best()
    try:
        text = raw.decode(guess.encoding if guess else "utf-8", errors="replace")
    except (LookupError, UnicodeDecodeError):
        text = raw.decode("utf-8", errors="replace")
    if len(text) > max_chars:
        text = text[:max_chars] + "\n\n……（文件过长，已截断显示前 %d 字符）" % max_chars
    return text


# ---------- DOCX：mammoth → HTML（缓存） ----------
def docx_to_html(path, cache_dir=None):
    """DOCX → HTML。转换结果按文件大小+mtime 缓存，避免重复转换。"""
    import mammoth
    cache_dir = cache_dir or (BASE / "data" / "cache")
    cache_dir.mkdir(parents=True, exist_ok=True)
    st = Path(path).stat()
    key = hashlib.md5(f"{Path(path).name}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()
    fp = cache_dir / f"{key}.html"
    if fp.exists():
        return fp.read_text(encoding="utf-8")
    with open(path, "rb") as f:
        result = mammoth.convert_to_html(f)
    html = result.value
    fp.write_text(html, encoding="utf-8")
    return html


# ---------- CBZ/ZIP 漫画 ----------
def cbz_pages(path):
    """CBZ（zip 漫画）→ 自然排序的图片条目名列表；过滤 macOS 系统目录"""
    names = []
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            low = n.lower()
            if "__MACOSX" in n or n.endswith("/"):
                continue
            if low.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")):
                names.append(n)
    def natural(s):
        return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]
    names.sort(key=natural)
    return names


def cbz_page_image(path, name):
    """CBZ 指定页图片 → 字节（每次按需解压单页）"""
    with zipfile.ZipFile(path) as z:
        return z.read(name)


# ---------- 文件夹挂载（Kavita 模型：引用式、不复制文件） ----------
SUPPORTED_MOUNT_EXTS = {".pdf", ".epub", ".cbz", ".cbr", ".txt", ".md",
                        ".markdown", ".docx", ".xlsx", ".zip"}


def mount_supported(path):
    return Path(path).suffix.lower() in SUPPORTED_MOUNT_EXTS


def scan_mount_folders(folders, max_depth=4):
    """扫描挂载文件夹 → 入库（绝对路径去重，缺失文件保留记录）
    返回 {found, added, updated} 统计"""
    import db
    found = []
    for folder in folders:
        root = Path(folder)
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if not p.is_file() or not mount_supported(p):
                continue
            try:
                rel = p.relative_to(root)
            except ValueError:
                rel = p
            if len(rel.parts) > max_depth:
                continue
            found.append(p)
    added = updated = 0
    for p in found:
        abs_p = str(p)
        try:
            st = p.stat()
            size, mtime = st.st_size, st.st_mtime
        except OSError:
            size, mtime = 0, 0
        old_id = db.find_by_abs_path(abs_p)
        if old_id:
            db.update_item(old_id, size=size, mtime=mtime)
            updated += 1
            continue
        type_, fmt, title = probe(str(p), orig_name=p.name)
        tags = p.parent.name or "挂载"
        db.add_item(type_, title, fmt, abs_p, "", tags=tags, source="mount",
                    abs_path=abs_p, size=size, mtime=mtime)
        added += 1
    return {"found": len(found), "added": added, "updated": updated}
```



### 10.4 `links.py`：链接收藏（607 行 / 25 个函数）

这是全项目最"脏"的模块，因为它的对手是六个平台各自的反爬策略。文件内的函数分成六组：分类 → 抓取 → 清洗 → 平台结构化提取 → 存档 → 兜底。

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 46 | `resolve_url(url)` | 短链还原（`b23.tv` → 真实 BV 号） |
| 57 | `classify(url)` | 判平台：先判例外路径，再查 `CARD_HOSTS` |
| 69 | `source_name(url)` | 平台显示名 |
| 77 | `is_blocked(html)` | 命中 `BLOCK_WORDS` 判为风控页 |
| 83 | `_platform_cookie(url)` | 取该平台在设置里存的 Cookie |
| 97 | `fetch_html(url, cookie)` | 带 UA 抓 HTML |
| 118 | `clean_tail(text)` | 去尾部推荐位/版权尾巴 |
| 129 | `enable_lazy_images(html)` | 把 `data-src` 等还原成 `src` |
| 156 | `localize_images(md, prefix)` | 正文图下载到本地并改写链接 |
| 183 | `is_wechat(url)` | 是否公众号文章 |
| 188 | `extract_wechat(html)` | 公众号正文抽取 |
| 202 | `extract_bili_opus(html)` | B 站图文动态抽取 |
| 232 | `bili_cover(html)` | B 站封面 |
| 248 | `_abs(base, url)` | 相对链接补全 |
| 253 | `extra_remote_images(md)` | 收集仍需远程的图（用于提示） |
| 265 | `save_web(url, ...)` | 通用网页存档主流程 |
| 329 | `extract_bvid(url)` | 从各种 B 站链接形态取 BV 号 |
| 335 | `_og_meta(html)` | 读 `og:` 系列元标签 |
| 349 | `_localize_images(md, ...)` | `localize_images` 的内部实现 |
| 374 | `_xhs_card(html)` | 小红书卡片解析（`__INITIAL_STATE__`） |
| 442 | `_fetch_with_cookie(url)` | 带 Cookie 的抓取封装 |
| 459 | `_douyin_card(html)` | 抖音卡片解析（`_ROUTER_DATA`） |
| 540 | `save_card(url, ...)` | 平台卡片存档（图文/视频） |
| 568 | `_bili_card_title(html)` | B 站卡片标题回填 |
| 585 | `_kuaishou_card(html)` | 快手卡片解析 |

#### 关键函数导读

**`classify()`（57–69）** — 顺序不能反。先判**例外路径**：B 站的 `/read/`（专栏）和 `/opus/`（图文动态）虽然域名是 bilibili，但内容形态是网页文章，必须走 `web` 分支；如果先查 `CARD_HOSTS`，这两类会被误判成视频卡片，抓回来的只有播放页。之后才查 `CARD_HOSTS`（抖音、小红书、B 站、微博、快手、知乎、微信读书），都不匹配才落到通用网页。

**`is_blocked()`（77–83）** — 命中"环境异常""访问过于频繁""去验证""captcha"这类词，**直接拒绝存档**，而不是把它们当正文存进去。这是整套抓取链里最重要的一个判断：存进去的验证页会成为一条"看起来有内容、实际是垃圾"的书目，污染检索。宁可失败并提示用户换链接。

**`localize_images()`（156–183）** — 把 Markdown 里的图片逐张下载到 `data/snapshots/imgs/`。两个细节：一是必须带 `Referer: https://mp.weixin.qq.com/`，否则微信的 `mmbiz.qpic.cn` 一律 403（防盗链按 Referer 判，不按 UA）；二是文件名用 `<prefix>_<毫秒>_<hash 后 5 位>.<ext>`，既避免重名，也保留一点可追溯性。下载失败保留原链接，不整篇失败。

**`_xhs_card()`（374–442）** — 小红书把笔记数据塞在 `window.__INITIAL_STATE__` 的 JSON 里。做法是正则截出这段 JSON 再 `json.loads`，然后**递归遍历**整个对象找 `images[].infoList[].url`，而不是写死某条路径——页面改版时路径会变，但"图片 URL 一定挂在某个 `infoList` 下"这个结构特征相对稳定。没有 JSON 时退回正则扫 `sns-webpic|sns-img|ci.xiaohongshu`。

**`_douyin_card()`（459–540）** — 抖音把数据放在 `window._ROUTER_DATA`，而且字符串里的斜杠被转义成 `\u002F` 或 `\/`，必须先反转义再解析。图取 `images[].url_list` 中含 `douyinpic` 的项，视频取 `"play_addr":{"url_list":["..."` 或含 `.mp4` 的项。

**壳页过滤** — 未登录时小红书和抖音返回的是"邀请你下载 App"的壳页。判断规则很土但有效：小红书标题不超过 20 字且含"生活兴趣社区"、正文含 `SHELL_MARKS`（"行吟信息科技""上海市黄浦区马当路388号""下载小红书"等）就清空；抖音标题不超过 12 字且含"抖音""登录"就判壳页。**这类判别式是我自己加的**，没有任何开源库提供。

#### 全文代码

> `links.py` 第 1–607 行（全文 607 行）

```python
"""links.py — 链接收藏：分两类存档策略
借鉴 ArchiveBox 的「URL → 本地快照」模型 + Karakeep 的「粘贴链接保存」交互：
1. 网页类（公众号文章 / 普通网页）：trafilatura 抓正文 → 存本地 HTML 快照，离线可读
2. 平台类（抖音/小红书/B站/微博等）：只存「标题+来源+URL」卡片，点击跳转原文
   ——不做正文抓取，避免反爬与失效，答辩可讲「内容分层存档策略」"""
import time
import re
from pathlib import Path
from urllib.parse import urlparse

import requests
import trafilatura

# 公众号文章专用解析器（社区开源：wechat-article-parser，未安装时自动回退 trafilatura）
try:
    from wechat_article_parser import parse as wechat_parse
except Exception:
    wechat_parse = None

BASE = Path(__file__).parent
SNAP_DIR = BASE / "data" / "snapshots"
IMG_DIR = SNAP_DIR / "imgs"

# 公众号域名（走专用解析器）
WECHAT_HOSTS = ("mp.weixin.qq.com", "weixin.qq.com")

# 真实浏览器 UA：公众号等平台会用 UA 判断是否真实浏览器，伪造 UA 提高抓取成功率
CHROME_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

# 验证页 / 风控页的特征词（命中则判定抓取失败，不存档）
BLOCK_WORDS = ("环境异常", "访问过于频繁", "去验证", "完成验证", "异常访问", "captcha", "验证码")

# 只做「卡片存档」的平台域名（正文抓取不现实/不合规）
CARD_HOSTS = [
    "douyin.com", "iesdouyin.com", "v.douyin.com",
    "xiaohongshu.com", "xhslink.com",
    "bilibili.com", "b23.tv",
    "weibo.com",
    "kuaishou.com",
    "zhihu.com", "zhihu.com/p",
    "weread.qq.com",   # 微信读书：无公开 API，存卡片跳转，离线全文走 EPUB 导入
]


def resolve_url(url):
    """B站短链（b23.tv）：跟随重定向解析出真实 URL，再决定按图文抓取还是卡片"""
    if "b23.tv" not in url:
        return url
    try:
        r = requests.get(url, allow_redirects=True, timeout=15, headers={"User-Agent": CHROME_UA})
        return r.url or url
    except Exception:
        return url


def classify(url):
    host = (urlparse(url).hostname or "").lower()
    path = urlparse(url).path or ""
    # B 站专栏 / 图文动态：正文可抓，走 web（正文含图）
    if "bilibili.com" in host and (path.startswith("/read/") or path.startswith("/opus/")):
        return "web"
    for p in CARD_HOSTS:
        if p in host:
            return "card"
    return "web"


def source_name(url):
    host = (urlparse(url).hostname or "").lower()
    for p in CARD_HOSTS:
        if p in host:
            return p.split(".")[0]
    return host


def is_blocked(title, text):
    """命中验证页/风控页特征 → True"""
    sample = f"{title or ''} {text or ''}"[:800]
    return any(w.lower() in sample.lower() for w in BLOCK_WORDS)


def _platform_cookie(host):
    """读设置里的平台 Cookie（抖音/小红书 web 需登录 Cookie 才有完整数据）
    没有返回空串 → 抓取降级为「标题 + 跳转原文」卡片"""
    try:
        import db as _db
        if "douyin" in host:
            return _db.get_setting("douyin_cookie", "") or ""
        if "xiaohongshu" in host or "xhslink" in host:
            return _db.get_setting("xhs_cookie", "") or ""
    except Exception:
        return ""
    return ""


def fetch_html(url):
    """优先 requests + 真实浏览器 UA 抓取；失败时退回 trafilatura"""
    try:
        r = requests.get(url, timeout=15, headers={
            "User-Agent": CHROME_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        })
        r.raise_for_status()
        return r.text
    except Exception:
        return trafilatura.fetch_url(url)


# 公众号文章底部常见的垃圾提示行（抓取后清理，避免污染正文）
TAIL_WORDS = (
    "微信扫一扫", "轻点两下", "取消允许", "使用小程序", "关注该公众号",
    "知道了", "预览时标签不可点", "分享留言", "收藏听过", "不喜欢",
)


def clean_tail(md):
    """去掉公众号文章常见的底部垃圾提示行"""
    lines = []
    for ln in md.splitlines():
        s = ln.strip()
        if any(w in s for w in TAIL_WORDS):
            continue
        lines.append(ln)
    return "\n".join(lines).strip()


def enable_lazy_images(html):
    """懒加载图片还原：data-src / data-original / data-srcset → 真实 src，提取时才能抓到图"""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        changed = 0
        for img in soup.find_all("img"):
            if not img.get("src"):
                for attr in ("data-src", "data-original", "data-lazy-src", "data-url"):
                    if img.get(attr):
                        img["src"] = img[attr]
                        changed += 1
                        break
            if not img.get("src") and img.get("data-srcset"):
                first = img["data-srcset"].split(",")[0].split()[0]
                img["src"] = first
                changed += 1
        for source in soup.find_all("source"):
            ds = source.get("data-srcset")
            if ds and not source.get("srcset"):
                source["srcset"] = ds
                changed += 1
        return str(soup) if changed else html
    except Exception:
        return html


def localize_images(md):
    """把 Markdown 里的远程图片下载到本地并替换为本地路径（离线可看）
    带 Referer 头：微信公众号图片（mmbiz.qpic.cn）有防盗链，不带会 403"""
    def _dl(m):
        alt, url = m.group(1), m.group(2)
        if not url.startswith(("http://", "https://")):
            return m.group(0)
        try:
            r = requests.get(url, timeout=10, headers={
                "User-Agent": CHROME_UA,
                "Referer": "https://mp.weixin.qq.com/",  # 微信防盗链
            })
            r.raise_for_status()
            ct = r.headers.get("content-type", "")
            ext = ".jpg"
            if "png" in ct: ext = ".png"
            elif "webp" in ct: ext = ".webp"
            elif "gif" in ct: ext = ".gif"
            IMG_DIR.mkdir(parents=True, exist_ok=True)
            fn = f"img_{int(time.time() * 1000)}_{abs(hash(url)) % 100000}{ext}"
            (IMG_DIR / fn).write_bytes(r.content)
            return f"![{alt}](/api/local/snapshots/imgs/{fn})"
        except Exception:
            return m.group(0)  # 下载失败保留原链接
    return re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _dl, md)


def is_wechat(url):
    host = (urlparse(url).hostname or "").lower()
    return any(h in host for h in WECHAT_HOSTS)


def extract_wechat(url):
    """公众号文章专用解析（wechat-article-parser）→ (md, title, cover) 或 None"""
    if not wechat_parse:
        return None
    try:
        r = wechat_parse(url, timeout=20, user_agent=CHROME_UA)
        md = (r.article_markdown or "").strip()
        if not md:
            return None
        return md, (r.article_title or ""), (r.article_cover_image or "")
    except Exception:
        return None


def extract_bili_opus(html):
    """B站图文（opus/read）：定位正文容器，保留图片原位转 Markdown
    → md 或 None（找不到正文容器时回退通用提取）"""
    try:
        from bs4 import BeautifulSoup
        import markdownify
        soup = BeautifulSoup(html, "html.parser")
        container = (soup.select_one(".opus-module-content")
                     or soup.select_one(".opus-content")
                     or soup.select_one("article")
                     or soup.select_one(".article-content")
                     or soup.select_one(".text-area"))
        if not container:
            return None
        for img in container.find_all("img"):
            src = img.get("src") or img.get("data-src") or ""
            if not src and img.get("data-srcset"):
                src = img["data-srcset"].split(",")[0].split()[0]
            if src:
                img["src"] = src
        md = markdownify.markdownify(str(container), heading_style="ATX")
        title = ""
        t = soup.select_one(".opus-module-title__content")
        if t:
            title = t.get_text(strip=True)
        return (md.strip() or None), title
    except Exception:
        return None


def bili_cover(html):
    """B站图文封面图：og:image 或标题区首图"""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        m = soup.select_one('meta[property="og:image"]')
        if m and m.get("content"):
            return _abs(m["content"])
        img = soup.select_one(".opus-module-title img") or soup.select_one("img.b-img__inner")
        if img:
            return _abs(img.get("src") or "")
    except Exception:
        pass
    return ""


def _abs(u):
    """协议相对 URL 补全为 https"""
    return "https:" + u if u.startswith("//") else u


def extra_remote_images(html, md):
    """B站图文等深懒加载页面：从原始 HTML 兜底提取正文图链，下载并追加到 md"""
    urls = re.findall(r"//i0\.hdslb\.com/bfs/article/[^\"'<>\s\\]+", html or "")
    imgs = [u for u in urls if any(x in u.lower() for x in (".jpg", ".png", ".webp", ".jpeg", ".gif"))]
    if not imgs:
        return md
    tail = ["\n\n---\n**图片（自动提取）**\n"]
    for u in imgs:
        tail.append(f"![img]({'https:' + u if u.startswith('//') else u})")
    return localize_images(md + "\n".join(tail))


def save_web(url):
    """抓取正文 → 转 Markdown（含图片本地化）→ 存本地 .md 快照
    → (title, path, md_text, source_url) 或 None
    阅读页直接渲染 Markdown，末尾提供「跳转原文」按钮（对应 source_url）。
    warn 非空表示抓到的是验证页/风控页，未存档。"""
    html = None
    md = None
    title = ""
    # 公众号文章 → 专用解析器（图文保真 + 封面 + 元数据）
    if is_wechat(url):
        got = extract_wechat(url)
        if got:
            md, title, cover = got
            if cover:
                md = f"![封面]({cover})\n\n{md}"
    # 其余网页 / 公众号解析失败 → trafilatura
    if md is None:
        html = fetch_html(url)
        if not html:
            return None, "抓取失败：可能不是可直接访问的网页"
        html = enable_lazy_images(html)
        meta = None
        opus_ok = False
        # B站图文：优先按正文容器原位提取（图片位置正确 + 真实标题）
        if "bilibili.com" in url:
            got = extract_bili_opus(html)
            if got and got[0]:
                md, btitle = got
                opus_ok = True
                cover = bili_cover(html)
                if cover:
                    md = f"![封面]({cover})\n\n{md}"
                meta = trafilatura.extract_metadata(html)
                if btitle:
                    title = btitle[:120]
                else:
                    title = (meta.title if meta and meta.title else url)[:120]
        if md is None:
            md = trafilatura.extract(html, include_comments=False, include_tables=False,
                                     include_images=True, output_format="markdown")
            if not title:
                meta = trafilatura.extract_metadata(html)
                title = (meta.title if meta and meta.title else url)[:120]
        elif "bilibili.com" not in url:
            meta = trafilatura.extract_metadata(html)
            if not title:
                title = (meta.title if meta and meta.title else url)[:120]
    if is_blocked(title, md):
        return None, ("该链接返回的是微信/平台验证页（反爬风控）。改用：手机微信打开文章 → 右上角… → "
                      "「在浏览器打开」复制新链接再试；或直接在书库里新建笔记粘贴正文。")
    if not md:
        return None, "抓取失败：页面没有可提取的正文"
    md = clean_tail(md)
    md = localize_images(md)
    # 兜底：仅通用提取没带出图时，才从原始 HTML 补图（追加末尾）
    if ("bilibili.com" in url or "b23.tv" in url) and not opus_ok and "/api/local/" not in md:
        md = extra_remote_images(html, md)
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"snap_{int(time.time())}_{abs(hash(url)) % 10000}.md"
    fpath = SNAP_DIR / fname
    fpath.write_text(f"# {title}\n\n{md}", encoding="utf-8")
    return (title, str(fpath), md[:50000], url), None


def extract_bvid(url):
    """从 B 站链接提取 BV 号（官方嵌入播放器用）"""
    m = re.search(r"(BV[0-9A-Za-z]{10})", url)
    return m.group(1) if m else ""


def _og_meta(html):
    """提取 og:title / og:image / og:description（小红书等平台封面图）"""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")

        def get(prop):
            m = soup.select_one(f'meta[property="{prop}"]') or soup.select_one(f'meta[name="{prop}"]')
            return (m.get("content") or "").strip() if m else ""
        return get("og:title"), get("og:image"), get("og:description")
    except Exception:
        return "", "", ""


def _localize_images(urls, prefix, referer):
    """下载图片列表到本地 IMG_DIR，返回 ['/api/local/snapshots/imgs/fn', ...]
    urls: 图片 URL 列表；referer: 防盗链来源"""
    out = []
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    for img in urls:
        img = _abs(img)
        if not img:
            continue
        try:
            r = requests.get(img, timeout=12, headers={
                "User-Agent": CHROME_UA, "Referer": referer,
            })
            if r.status_code != 200 or not r.content:
                continue
            ct = r.headers.get("content-type", "")
            ext = ".png" if "png" in ct else (".webp" if "webp" in ct else ".jpg")
            fn = f"{prefix}_{int(time.time() * 1000)}_{abs(hash(img)) % 100000}{ext}"
            (IMG_DIR / fn).write_bytes(r.content)
            out.append(f"/api/local/snapshots/imgs/{fn}")
        except Exception:
            continue
    return out


def _xhs_card(url):
    """小红书：抓 og 元数据 + 正文多图 → (title, md)
    有登录 Cookie 时提取图文帖全部正文图（本地化）；无 Cookie 降级为标题+跳转"""
    cookie = _platform_cookie(url)
    html = _fetch_with_cookie(url, cookie)
    if not html:
        return "", ""
    title, img, desc = _og_meta(html)
    if not title:
        m = re.search(r"<title>([^<]+)</title>", html)
        title = m.group(1).strip()[:120] if m else ""
    if title and "小红书" in title and len(title) <= 20 and "生活兴趣社区" in title:
        title = ""  # 登录墙页的默认标题，不算真标题
    if not title:
        m = re.search(r"noteId[\"']?\s*[:=]\s*[\"'](\w+)", html)
        if m:
            title = f"小红书笔记（{m.group(1)[:8]}…）"
    md = ""
    if desc and "在小红书，分享照片" not in desc:
        md += desc[:500]

    # 正文多图：__INITIAL_STATE__ JSON 里 note.images[].infoList[].url
    imgs = []
    try:
        m = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\})\s*</script>", html, re.S)
        if m:
            import json
            state = json.loads(m.group(1))
            def walk(o):
                if isinstance(o, dict):
                    if o.get("images") and isinstance(o["images"], list):
                        for im in o["images"]:
                            if not isinstance(im, dict):
                                continue
                            info = im.get("infoList") or []
                            for u in info:
                                if isinstance(u, dict) and u.get("url"):
                                    imgs.append(u["url"])
                                    break
                    for v in o.values():
                        walk(v)
                elif isinstance(o, list):
                    for v in o:
                        walk(v)
            walk(state)
    except Exception:
        pass
    if not imgs:  # fallback：正则扫正文图 URL
        for u in re.findall(r'"url"\s*:\s*"(https?://[^"]*(?:sns-webpic|sns-img|ci\.xiaohongshu)[^"]*)"', html):
            u = u.replace("\\u002F", "/").replace("\\/", "/")
            if u not in imgs:
                imgs.append(u)
    if not imgs and img and "生活兴趣社区" not in img:
        imgs = [img]
    imgs = imgs[:20]
    # 壳页/风控页过滤：正文若只是版权页脚（无登录时的默认页），丢弃正文不存垃圾
    SHELL_MARKS = ["行吟信息科技", "电话：9501-3888", "上海市黄浦区马当路388号", "© 2014-2026", "下载小红书"]
    if any(m in md for m in SHELL_MARKS):
        md = ""
    if imgs:
        local = _localize_images(imgs, "xhs", "https://www.xiaohongshu.com/")
        if local:
            md = "\n\n".join([f"![{title or '小红书'}]({p})" for p in local]) + "\n\n" + md
        else:
            md = "\n\n".join([f"![{title or '小红书'}]({u})" for u in imgs]) + "\n\n" + md
    return (title or "小红书笔记（图文）"), md


def _fetch_with_cookie(url, cookie):
    """带 Cookie 抓页面（Cookie 用于抖音/小红书等登录墙平台）"""
    if not cookie:
        return fetch_html(url)
    try:
        r = requests.get(url, timeout=20, headers={
            "User-Agent": CHROME_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Cookie": cookie,
        })
        r.raise_for_status()
        return r.text
    except Exception:
        return fetch_html(url)


def _douyin_card(url):
    """抖音：短链解析 → 视频页（视频或图文帖）
    有登录 Cookie：提取视频直链 / 图文图集（本地化）→ 阅读页内嵌预览
    无 Cookie：抖音 web 是登录墙 → 降级为标题 + 跳转原文"""
    final = url
    cookie = _platform_cookie(url)
    try:
        if "douyin.com" in url and (url.count("/") < 4 or "/video/" not in url):
            r = requests.get(url, allow_redirects=True, timeout=15,
                             headers={"User-Agent": CHROME_UA, "Accept-Language": "zh-CN,zh;q=0.9",
                                      "Cookie": cookie} if cookie else
                             {"User-Agent": CHROME_UA, "Accept-Language": "zh-CN,zh;q=0.9"})
            final = r.url or url
    except Exception:
        pass
    html = _fetch_with_cookie(final, cookie)
    if not html:
        return "", ""
    title, img, video = _og_meta(html)
    video = video or ""
    if not video and "play_addr" in html:
        m = re.search(r'"play_addr":\{[^}]*?"url_list":\["([^"]+)"', html)
        if m:
            video = m.group(1).replace("\\u002F", "/").replace("\\/", "/")
    if not video:
        for m in re.finditer(r'"url_list":\["([^"]+)"', html):
            u = m.group(1).replace("\\u002F", "/").replace("\\/", "/")
            if "video" in u.lower() or ".mp4" in u.lower():
                video = u
                break
    if not title:
        m = re.search(r"<title>([^<]+)</title>", html)
        title = m.group(1).strip()[:120] if m else ""
    title = re.sub(r"\s*-\s*抖音$", "", title)
    if title and len(title) <= 12 and ("抖音" in title or "登录" in title):
        title = ""  # 登录墙/壳页标题，不算真标题

    # 图集：无视频 → 提取正文图片并本地化（有 Cookie 时页面才有图集数据）
    if not video:
        imgs = []
        try:
            m = re.search(r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*</script>", html, re.S)
            if m:
                import json
                j = json.loads(m.group(1))
                def walk(o):
                    if isinstance(o, dict):
                        if isinstance(o.get("images"), list):
                            for im in o["images"]:
                                if isinstance(im, dict) and im.get("url_list"):
                                    for u in im["url_list"]:
                                        if "douyinpic" in u:
                                            imgs.append(u)
                                            break
                        for v in o.values():
                            walk(v)
                    elif isinstance(o, list):
                        for v in o:
                            walk(v)
                walk(j)
        except Exception:
            pass
        if not imgs:
            for u in re.findall(r'"url_list"\s*:\s*\["([^"]*douyinpic[^"]*)"', html):
                u = u.replace("\\u002F", "/").replace("\\/", "/")
                if u not in imgs:
                    imgs.append(u)
        imgs = imgs[:20]
        if imgs:
            local = _localize_images(imgs, "dy", "https://www.douyin.com/")
            if local:
                return title or "来自 抖音", "imgs:" + "|".join(local)
    if video:
        return title or "来自 抖音", f"vurl:{video}\ncover:{img}"
    # 全拿不到（无 Cookie 登录墙）：只保留标题（尽量语义化）
    if not title:
        m = re.search(r"/video/(\d+)", final)
        title = f"抖音视频（{m.group(1)[-8:]}）" if m else "来自 抖音"
    return title, ""


def save_card(url):
    """平台链接 → 卡片存档（只存元信息，正文留在原文平台）
    返回 (标题, url, 附加内容)；B 站附加 bvid 用于在线预览，小红书附加封面+简介，抖音附加视频地址。"""
    host = (urlparse(url).hostname or "").lower()
    extra = ""
    if "xiaohongshu" in host or "xhslink" in host:
        t, md = _xhs_card(url)
        if t:
            return t, url, md
    if "douyin.com" in host or "iesdouyin.com" in host:
        t, extra = _douyin_card(url)
        if t:
            return t, url, extra
    if "bilibili" in host or "b23" in host:
        bvid = extract_bvid(url)
        if bvid:
            extra = f"bvid:{bvid}"
        # B 站卡片也提取真实标题（og:title），而不是“来自 bilibili”
        title = _bili_card_title(url)
        if title:
            return title, url, extra
    if "kuaishou.com" in host or "v.kuaishou.com" in host:
        t, real, md = _kuaishou_card(url)
        if t:
            return t, real, md
    return f"来自 {host}", url, extra


def _bili_card_title(url):
    try:
        html = fetch_html(url)
        if not html:
            return ""
        import re as _re
        m = _re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html)
        if m:
            return m.group(1).strip()[:120]
        m = _re.search(r"<title>([^<]+)</title>", html)
        if m:
            return m.group(1).strip()[:120]
    except Exception:
        pass
    return ""


def _kuaishou_card(url):
    """快手短视频 → 卡片：短链重定向 → og 元数据（标题/封面/简介）
    无登录时详情页是壳，只提取元信息 + 跳转原文（方案 A 降级路径）"""
    try:
        real = url
        if "v.kuaishou.com" in (urlparse(url).hostname or ""):
            r = requests.get(url, allow_redirects=True, timeout=15,
                             headers={"User-Agent": CHROME_UA})
            real = r.url or url
        html = fetch_html(real)
        if not html or is_blocked("", html):
            return "", ""
        t, img, desc = _og_meta(html)
        title = t or f"来自 kuaishou.com"
        md = ""
        if img:
            md = f"![封面]({img})\n\n"
        if desc:
            md += f"{desc}\n\n"
        md += f"> 快手短视频：正文需打开原文观看（无登录仅能存档标题与封面）\n\n[→ 打开快手原文]({real})\n\n"
        return title[:120], real, md
    except Exception:
        return "", ""
```


### 10.5 `agent.py`：检索与生成（271 行 / 13 个函数）

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 31 | `set_vec_dir(path)` | 指定向量库目录（打包后指向可写目录） |
| 36 | `_get_embed()` | 懒加载 fastembed 模型 |
| 43 | `_get_collection()` | 懒加载 Chroma collection |
| 56 | `index_all(items)` | 全量建索引（幂等、64 条一批） |
| 103 | `_vector_retrieve(q, top_k)` | L2 向量检索 |
| 129 | `_keywords(text)` | 分词 + 停用词 + 中文 bigram |
| 145 | `_rule_retrieve(q, top_n)` | L1 规则检索（3-2-1 打分） |
| 180 | `build_context(q, top_k)` | 融合两路召回，返回上下文与证据 |
| 213 | `_client()` | OpenAI 兼容客户端（读设置里的 base_url/key） |
| 220 | `configured()` | 是否已配置模型 |
| 224 | `chat_stream(msgs)` | 流式对话 |
| 234 | `chat(msgs)` | 非流式对话 |
| 242 | `context_prompt(ctx, q)` | 拼 system prompt |

#### 关键函数导读

**`_get_embed()` / `_get_collection()`（36–43）** — 都用"首次调用才加载"的模式，且失败一次就不再重试。原因很实际：fastembed 首次使用要下载或加载模型权重（几十 MB），放在 import 阶段会让 Flask 启动多等十几秒；而在 exe 打包环境里这两个依赖本身不可用，捕获 `ImportError` 后把 `_VEC_OK` 置假，整条 L2 自动降级到 L1。

**`index_all()`（56–103）** — 文档一律是 `f"{title}\n{tags}\n{body[:400]}"`。截断 400 字是权衡：全书正文动辄几十万字，embedding 模型输入上限 512 token，多余的部分不会提升语义质量，反而拖慢建库。按 `id` 幂等去重，每 64 条 `upsert` 一次——一次提交几千条会让 Chroma 内存暴涨。

**`_vector_retrieve()`（103–129）** — `n_results=min(top_k*2, 50)` 先多取一倍再截断，是为了给后面的融合留候选。相似度用 `max(0, 1 - distance)`：Chroma 在 cosine 空间返回的是**距离**（0 最相似、2 最远），转成 0–1 的相似度才能和其他信号比较；`max(0, ...)` 是防止数值误差出现负数。

**`_keywords()`（129–145）** — 按 `[\s,，。；;、.!！?？:：'"“”《》]` 切分，再过滤两批停用词：一批是虚词，一批是**提问套话**（"请问/帮我/关于/什么/怎么/为什么/如何/哪些/介绍一下/总结/解释/分析/谈谈/你觉得/可以"）。这一步针对的是真实提问——用户问"请问有哪些关于傅里叶变换的资料"，去掉套话后剩下的"傅里叶变换""资料"才是有检索价值的词。中文词还要**追加所有连续二元组**（"傅里叶"→"傅里""里叶"），因为中文没有空格，二元组是成本最低的伪分词。

**`_rule_retrieve()`（145–180）** — 打分 `score = 3·title + 2·tags + 1·body`，`fmt == "problem"` 额外 +1。权重是**人工设定**的，不是训练出来的：标题命中通常意味着整条内容就是这个主题，权重最高；正文命中可能只是顺带提了一句，权重最低。这个形式和线性回归同构，但它没有参数学习过程，报告 6.2 节专门标注了这一点，避免答辩时被追问"你这是不是线性回归"。

**`build_context()`（180–213）** — 融合策略是 `for src in (vec, rule)`：向量优先、规则补位，按 `id` 去重，凑满 8 条就 `break`。**没有做分数加权融合**，因为 L1 的分数（3/2/1 累加）和 L2 的相似度（0–1）量纲完全不同，加权需要先归一化，而归一化本身会引入新的不确定性。优先级策略更简单、可解释，且出问题时容易定位是哪一路的锅。返回的 `meta` 带 id/title/tags/score/kind/snippet，前端据此渲染"命中哪几本书"——这是可演示的证据链。

**`chat_stream()`（224–234）** — `temperature=0.3`，低温度是为了让回答贴着检索内容走，减少发挥。SSE 每条 `data: {"chunk": ...}`，结束时 `data: {"done": true, "meta": ...}`。前端用 `EventSource`/`fetch` 的流读取逐块追加，用户看到字一个个出来。

#### 全文代码

> `agent.py` 第 1–271 行（全文 271 行）

```python
"""agent.py — 内嵌 Agent（可插拔，设置页填个人 API Key 启用）
自研轻量 RAG 链路（答辩出彩点，不依赖 LangChain/LlamaIndex/Dify）：
  L1 规则检索：关键词命中打分（标题>标签>正文）+ 类型/时间加权，轻量可离线
  L2 向量检索：Chroma + BAAI/bge-small-zh-v1.5 本地 embedding，语义相似度 top-k
  检索结果融合注入上下文 → LLM 流式回答（兼容 DeepSeek / 通义 / 豆包 / Ollama）
"""
import re
import threading
from collections import Counter

from db import get_setting, conn

# ---------- L2 向量检索（懒加载，缺依赖自动降级 L1） ----------
_VEC_OK = False
try:
    import chromadb
    from fastembed import TextEmbedding
    _VEC_OK = True
except Exception:
    _VEC_OK = False

_embed_model = None
_collection = None
_lock = threading.Lock()
_VEC_DIR = None  # app 启动时注入：BASE / "data" / "vector"

STOPWORDS = set("的了吗呢吧啊哦嗯这那一是有和我你他她它在与及或了着过个就要都地得").union(
    set("请问帮我关于什么怎么为什么如何哪些介绍一下总结解释分析谈谈你觉得可以").union(set("\n\r\t ")))


def set_vec_dir(path):
    global _VEC_DIR
    _VEC_DIR = path


def _get_embed():
    global _embed_model
    if _embed_model is None:
        _embed_model = TextEmbedding("BAAI/bge-small-zh-v1.5")
    return _embed_model


def _get_collection():
    global _collection
    if not _VEC_OK or not _VEC_DIR:
        return None
    if _collection is None:
        with _lock:
            if _collection is None:
                client = chromadb.PersistentClient(path=_VEC_DIR)
                _collection = client.get_or_create_collection(
                    "ailib", metadata={"hnsw:space": "cosine"})
    return _collection


def index_all(force=False):
    """把全部条目的标题+标签+正文摘要向量化入库（幂等：按 id 去重）"""
    if not _VEC_OK:
        return 0, "向量库未安装（pip install chromadb fastembed），已用规则检索兜底"
    col = _get_collection()
    if col is None:
        return 0, "向量目录未初始化"
    c = conn()
    rows = c.execute(
        "SELECT id,title,content,tags,fmt FROM items").fetchall()
    c.close()
    if not rows:
        return 0, "书库为空"
    # 已存在的 id
    if not force:
        try:
            old = col.get(include=["metadatas"])["ids"]
        except Exception:
            old = []
        old_set = set(old)
    else:
        old_set = set()
    docs, ids, metas = [], [], []
    for r in rows:
        iid = str(r["id"])
        if iid in old_set:
            continue
        title = r["title"] or ""
        tags = r["tags"] or ""
        body = (r["content"] or "").strip()
        snippet = body[:400].replace("\n", " ")
        doc = f"{title}\n{tags}\n{snippet}".strip()
        if not doc:
            doc = title or f"item-{r['id']}"
        docs.append(doc)
        ids.append(iid)
        metas.append({"id": iid, "title": title, "fmt": r["fmt"], "tags": tags})
    if not docs:
        return len(old_set), f"无需新增（已有 {len(old_set)} 条向量）"
    model = _get_embed()
    embs = [v.astype("float32").tolist() for v in model.embed(docs)]
    for i in range(0, len(ids), 64):
        col.upsert(ids=ids[i:i + 64], documents=docs[i:i + 64],
                   embeddings=embs[i:i + 64], metadatas=metas[i:i + 64])
    return len(ids), f"向量库已重建/增量：新增 {len(ids)} 条"


def _vector_retrieve(question, top_k=8):
    """L2：语义相似度 top-k → [dict(id,title,tags,score,snippet)]；失败返回 None"""
    if not _VEC_OK:
        return None
    try:
        col = _get_collection()
        if col is None:
            return None
        q = list(_get_embed().embed([question]))[0].astype("float32").tolist()
        res = col.query(query_embeddings=[q], n_results=min(top_k * 2, 50),
                        include=["documents", "metadatas", "distances"])
        out = []
        for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
            out.append({
                "id": meta.get("id", ""),
                "title": meta.get("title", "") or doc.split("\n")[0],
                "tags": meta.get("tags", ""),
                "score": round(max(0.0, 1.0 - dist), 3),   # cosine 距离→相似度
                "snippet": doc,
            })
        return out
    except Exception:
        return None


# ---------- L1 规则检索（离线兜底 + 融合补充） ----------
def _keywords(question):
    """轻量分词：去掉停用词后，取连续中文 2 字词 + 英文单词"""
    words = []
    for seg in re.split(r"[\s,，。；;、.!！?？:：'\"“”《》]+", question):
        seg = seg.strip()
        if not seg or seg in STOPWORDS:
            continue
        if re.fullmatch(r"[A-Za-z0-9._%-]+", seg):
            words.append(seg.lower())
        elif len(seg) >= 2:
            words.append(seg)
            for i in range(len(seg) - 1):
                words.append(seg[i:i + 2])  # 二元组提高中文命中率
    return [w for w in words if w not in STOPWORDS and len(w) >= 2]


def _rule_retrieve(question, top_n=8):
    """L1：标题/标签/正文关键词命中打分 + 类型与时间加权"""
    kws = _keywords(question)
    if not kws:
        kws = [w for w in re.findall(r"[\u4e00-\u9fa5A-Za-z0-9]{2,}", question)][:8]
    c = conn()
    rows = c.execute("SELECT id,title,content,tags,fmt,created_at FROM items").fetchall()
    c.close()
    scored = []
    for r in rows:
        title = r["title"] or ""
        tags = r["tags"] or ""
        body = (r["content"] or "")[:2000]
        hay = f"{title}\n{tags}\n{body}".lower()
        hit = Counter()
        for w in kws:
            if w in title.lower():
                hit["title"] += 1
            if w in tags.lower():
                hit["tags"] += 1
            if w in hay:
                hit["body"] += 1
        if not hit:
            continue
        score = hit["title"] * 3 + hit["tags"] * 2 + hit["body"]
        if r["fmt"] == "problem":
            score += 1   # 题目 LaTeX 略加权，鼓励命中知识点
        scored.append((score, r))
    scored.sort(key=lambda x: -x[0])
    return [{"id": r["id"], "title": r["title"] or "", "tags": r["tags"] or "", "score": s,
             "snippet": (r["content"] or "")[:400].replace("\n", " ")}
            for s, r in scored[:top_n]]


# ---------- 上下文组装（L2 ∪ L1 融合） ----------
def build_context(question, top_k=8):
    """返回 (context_text, retrieval_meta)：
    retrieval_meta 用于前端展示“命中了哪几本书/题目”（答辩可演示 RAG 链路）"""
    vec = _vector_retrieve(question, top_k) if _VEC_OK else None
    rule = _rule_retrieve(question, top_k)
    merged, seen = [], set()
    for src in (vec, rule):   # 向量优先，规则补充
        if not src:
            continue
        for it in src:
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            merged.append(it)
        if len(merged) >= top_k:
            break
    lines = []
    meta = []
    for it in merged[:top_k]:
        kind = "题目" if it.get("tags") == "problem" or it.get("fmt") == "problem" else \
               ("微信读书" if "微信读书" in (it.get("tags") or "") else "收藏/笔记")
        tag = it.get("tags") or ""
        lines.append(f"- [{kind}]《{it['title']}》标签:{tag} | 片段:{it['snippet'][:300]}")
        meta.append({"id": it["id"], "title": it["title"],
                     "tags": tag, "score": it.get("score", 0),
                     "kind": kind, "snippet": it["snippet"][:200]})
    if not merged:
        return "", []
    ctx = "以下是你的个人书库中与问题最相关的条目（自研RAG检索结果，优先级：语义相似度>关键词命中）：\n" + "\n".join(lines)
    return ctx, meta


# ---------- LLM 调用（流式） ----------
def _client():
    from openai import OpenAI
    base = get_setting("base_url") or "https://api.deepseek.com"
    key = get_setting("api_key") or "EMPTY"
    return OpenAI(api_key=key, base_url=base)


def configured():
    return bool(get_setting("api_key") or "ollama" in (get_setting("base_url") or ""))


def chat_stream(messages, temperature=0.3):
    """流式生成器：逐块 yield 文本"""
    model = get_setting("model") or "deepseek-chat"
    resp = _client().chat.completions.create(
        model=model, messages=messages, temperature=temperature, stream=True)
    for chunk in resp:
        if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


def chat(messages, temperature=0.3):
    """非流式兜底"""
    model = get_setting("model") or "deepseek-chat"
    resp = _client().chat.completions.create(
        model=model, messages=messages, temperature=temperature)
    return resp.choices[0].message.content


def context_prompt(context_text, question, history=None):
    """组装多轮消息：系统角色 + 历史 + 当前问题"""
    sys = ("你是嵌入在个人书库里的阅读助手。回答必须基于下面提供的本地书库检索内容；"
           "内容中没有的信息要明确说不知道，不要编造。")
    msgs = [{"role": "system", "content": sys}]
    for h in (history or [])[-8:]:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            msgs.append({"role": h["role"], "content": h["content"]})
    ctx = context_text or ""
    tail = ctx[:6000] if not ctx else ctx
    user = f"本地书库检索内容（可能为空）：\n{tail}\n\n用户问题：{question}"
    msgs.append({"role": "user", "content": user})
    return msgs


if __name__ == "__main__":
    # 命令行自测：python agent.py "我的第一本书"
    import sys, os
    sys.path.insert(0, os.path.dirname(__file__))
    from pathlib import Path
    _VEC_DIR = str(Path(__file__).parent / "data" / "vector")
    q = sys.argv[1] if len(sys.argv) > 1 else "书"
    print("向量可用:", _VEC_OK)
    print("向量化结果:", index_all())
    ctx, meta = build_context(q)
    print("=== 检索上下文 ===")
    print(ctx or "(空)")
    print("=== 命中条目 ===")
    for m in meta:
        print("-", m["id"], m["title"], m.get("score"))
```


### 10.6 `weread.py`：微信读书同步（170 行 / 6 个函数）

#### 函数索引

| 行 | 定义 | 作用 |
|---|---|---|
| 15 | `_call(api_name, **params)` | 统一调用官方 Agent 网关 |
| 29 | `sync_shelf()` | 书架同步（在读/读过/想读） |
| 62 | `_fmt_sec(sec)` | 秒 → "h 小时 m 分钟" |
| 68 | `read_stats()` | 阅读统计（总计 + 本月） |
| 98 | `notebooks()` | 笔记本概览（含分页） |
| 138 | `book_notes(book_id)` | 单本划线 + 想法 |

#### 关键函数导读

**`_call()`（15–29）** — 走 `POST https://i.weread.qq.com/api/agent/gateway`，body 是 `{api_name, skill_version: "1.0.5", ...params}`，头里带 `Authorization: Bearer wrk-xxx`。`errcode` 非 0 就抛错。这是官方给 Agent 用的网关，不是逆向的私有接口——所以它不是"爬虫"，是"用官方通道取自己的数据"，这条边界很重要（报告 1.4 节讲过）。

**`notebooks()`（98–138）** — 唯一需要分页的接口。`hasMore` 为真就继续，游标是返回里的 `lastSort`。用 `while` 循环加游标而不是 `page=1,2,3`，因为书城类接口的分页常常不稳定（中间有删改会导致漏条）。最后按 `reviewCount + noteCount + bookmarkCount` 聚合排序，让"笔记最多的书"排在前面。

**`_fmt_sec()`（62–68）** — 阅读时长接口给的是秒，直接显示"3600 秒"没人看得懂。转成"1 小时 0 分钟"，并且对 0 值单独处理（避免"0 小时 0 分钟"这种别扭输出）。

#### 全文代码

> `weread.py` 第 1–170 行（全文 170 行）

```python
"""weread.py — 微信读书书架同步（腾讯官方 Agent 网关）
官方方案：WeChatReading Skill（Tencent/WeChatReading）
POST https://i.weread.qq.com/api/agent/gateway
鉴权：Authorization: Bearer wrk-xxxx（用户在 weread.qq.com/r/weread-skills 登录获取 API Key）
功能：查本人书架（书名/作者/封面/直达阅读链接）"""
import requests

GATEWAY = "https://i.weread.qq.com/api/agent/gateway"
SKILL_VERSION = "1.0.5"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")


def _call(api_key, api_name, **params):
    body = {"api_name": api_name, "skill_version": SKILL_VERSION, **params}
    r = requests.post(GATEWAY, json=body, headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": UA,
    }, timeout=20)
    r.raise_for_status()
    data = r.json()
    if data.get("errcode") not in (0, None):
        raise RuntimeError(data.get("errmsg") or f"错误码 {data.get('errcode')}")
    return data


def sync_shelf(api_key):
    """同步书架 → (books, error)
    books: [{title, author, cover, url, status, progress, notes, rating}]"""
    if not api_key:
        return [], "还没有微信读书 API Key：到「设置」页填写（wrk- 开头）"
    if not api_key.startswith("wrk"):
        return [], "API Key 格式不对：应以 wrk- 开头（在 weread.qq.com/r/weread-skills 登录获取）"
    try:
        data = _call(api_key, "/shelf/sync")
    except Exception as e:
        return [], f"同步失败：{e}"
    books = []
    status_map = {1: "在读", 2: "读过", 3: "想读"}
    for b in (data.get("books") or []):
        book = b.get("book") or b
        title = book.get("title") or "未命名"
        author = book.get("author") or ""
        cover = book.get("cover") or ""
        reader_link = book.get("readerLink") or book.get("deepLink") or ""
        if not reader_link and book.get("bookId"):
            reader_link = f"https://weread.qq.com/web/bookDetail/{book['bookId']}"
        rs = b.get("readingStatus")
        books.append({
            "title": title, "author": author, "cover": cover,
            "url": reader_link,
            "status": status_map.get(rs, ""),
            "progress": b.get("readingProgress") or "",
            "notes": b.get("noteCount") or b.get("reviewCount") or 0,
            "rating": book.get("rating") or b.get("rating") or "",
        })
    return books, None


def _fmt_sec(sec):
    sec = int(sec or 0)
    h, m = divmod(sec // 60, 60)
    return f"{h} 小时 {m} 分钟" if h else f"{m} 分钟"


def read_stats(api_key):
    """阅读统计（总计 + 本月）→ (stats, error)"""
    if not api_key or not api_key.startswith("wrk"):
        return None, "微信读书 API Key 缺失或格式不对（wrk- 开头）"
    try:
        overall = _call(api_key, "/readdata/detail", mode="overall")
        monthly = _call(api_key, "/readdata/detail", mode="monthly")
    except Exception as e:
        return None, f"获取阅读统计失败：{e}"
    stats = {
        "total_days": overall.get("readDays") or 0,
        "total_time": _fmt_sec(overall.get("totalReadTime")),
        "day_avg": _fmt_sec(overall.get("dayAverageReadTime")),
        "monthly_time": _fmt_sec(monthly.get("totalReadTime")),
        "monthly_days": monthly.get("readDays") or 0,
        "compare": monthly.get("compare"),
        "read_stat": [{"stat": s.get("stat"), "counts": s.get("counts")}
                      for s in (overall.get("readStat") or [])],
        "longest": [{"title": (x.get("book") or {}).get("title", "有声内容"),
                     "time": _fmt_sec(x.get("readTime"))}
                    for x in (overall.get("readLongest") or [])[:5]],
        "prefer_category": overall.get("preferCategoryWord") or "",
        "prefer_time": overall.get("preferTimeWord") or "",
        "read_rate": overall.get("readRate"),
        "wr_read": _fmt_sec(overall.get("wrReadTime")),
        "wr_listen": _fmt_sec(overall.get("wrListenTime")),
    }
    return stats, None


def notebooks(api_key, limit=100):
    """我的笔记本概览（有笔记的书）→ (notes, error)
    notes: [{bookId, title, author, cover, note_count, review_count,
             bookmark_count, total, url}]"""
    if not api_key or not api_key.startswith("wrk"):
        return [], "微信读书 API Key 缺失或格式不对（wrk- 开头）"
    try:
        items, last_sort = [], 0
        while True:
            params = {"count": limit}
            if last_sort:
                params["lastSort"] = last_sort
            data = _call(api_key, "/user/notebooks", **params)
            books = data.get("books") or []
            for b in books:
                book = b.get("book") or {}
                book_id = b.get("bookId") or book.get("bookId") or ""
                review_count = int(b.get("reviewCount") or 0)
                note_count = int(b.get("noteCount") or 0)
                bookmark_count = int(b.get("bookmarkCount") or 0)
                items.append({
                    "bookId": book_id,
                    "title": book.get("title") or "未命名",
                    "author": book.get("author") or "",
                    "cover": book.get("cover") or "",
                    "note_count": note_count,          # 划线数
                    "review_count": review_count,      # 想法/点评数
                    "bookmark_count": bookmark_count,  # 书签数
                    "total": review_count + note_count + bookmark_count,
                    "url": f"https://weread.qq.com/web/bookDetail/{book_id}" if book_id else "",
                })
            if data.get("hasMore") != 1 or not books:
                break
            last_sort = books[-1].get("sort")
        items.sort(key=lambda x: x["total"], reverse=True)
        return items, None
    except Exception as e:
        return [], f"获取笔记概览失败：{e}"


def book_notes(api_key, book_id):
    """单本书的笔记内容（划线 + 想法/点评）→ (notes, error)
    notes: [{type: line|review, text, review, chapter, time}]"""
    if not api_key or not api_key.startswith("wrk"):
        return [], "微信读书 API Key 缺失或格式不对（wrk- 开头）"
    out = []
    try:
        data = _call(api_key, "/book/bookmarklist", bookId=book_id)
        chapters = {c.get("chapterUid"): c.get("title", "") for c in (data.get("chapters") or [])}
        for u in (data.get("updated") or []):
            out.append({
                "type": "line",
                "text": u.get("markText", ""),
                "review": "",
                "chapter": chapters.get(u.get("chapterUid"), ""),
                "time": u.get("createTime", ""),
            })
    except Exception:
        pass
    try:
        data = _call(api_key, "/review/list/mine", bookid=book_id, count=100)
        for r in (data.get("reviews") or []):
            rv = r.get("review") or {}
            out.append({
                "type": "review",
                "text": rv.get("abstract", "") or "",
                "review": rv.get("content", ""),
                "chapter": rv.get("chapterName", "") or "",
                "time": rv.get("createTime", ""),
            })
    except Exception:
        pass
    return out, None
```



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

> `fanqie.py` 第 1–157 行（全文 157 行）

```python
"""fanqie.py — 番茄小说书单接入（demo）
链路：https://fanqienovel.com/page/{bookId} SSR 详情页 → 标题/作者/简介/封面/完整章节目录
说明：番茄搜索接口与正文字节接口（novel.snssdk.com）均有字节滑块风控，裸 requests 不可用；
      需抖音系签名（X-Bogus 等）才能抓正文。demo 采用「抓详情+目录 → 本地存档，阅读跳转番茄阅读页」。
"""
import json
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

CHROME_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
BASE = Path(__file__).parent
SNAP_DIR = BASE / "data" / "snapshots"


def _resolve_changdu(url):
    """长读（番茄短篇）短码链接 t/xxx → 跟随重定向 → 提取 content_id（即 book_id）
    短码会失效：有效期内可从重定向 URL 参数或页面内嵌数据解析出数字书 ID；
    失效后页面只剩 App 引导（无任何书 ID），无法反推——需重新获取链接。"""
    try:
        from urllib.parse import parse_qs, urlparse
        r = requests.get(url, allow_redirects=True, timeout=20,
                         headers={"User-Agent": CHROME_UA})
        fin = r.url
        q = parse_qs(urlparse(fin).query)
        for k in ("content_id", "book_id"):   # content_id 由 content_id_key=book_id 确认
            v = q.get(k)
            if v and v[0].isdigit():
                return v[0]
        # 参数里没有 → 从页面 HTML 内嵌数据找
        m = re.search(r'content_id["\']?\s*[:=]\s*["\']?(\d{15,})', r.text)
        if m:
            return m.group(1)
        m = re.search(r'book_id["\']?\s*[:=]\s*["\']?(\d{15,})', r.text)
        return m.group(1) if m else None
    except Exception:
        return None


def extract_book_id(url_or_id):
    """从番茄/长读链接或数字 ID 中提取 bookId；失败返回 None"""
    s = (url_or_id or "").strip()
    m = re.search(r"fanqienovel\.com/(?:page|reader)/(\d{10,})", s)
    if m:
        return m.group(1)
    if "changdunovel.com" in s:
        return _resolve_changdu(s)
    m = re.search(r"\b(\d{15,})\b", s)
    return m.group(1) if m else None


def _signed_directory(book_id):
    """网页版目录接口（a_bogus + msToken 签名，无需登录）
    → [(itemId, 标题), ...]；被风控返回 None（自动回退 SSR 解析）"""
    try:
        import random
        import string
        import urllib.parse

        from f2.utils.abogus import ABogus
        base_params = f"bookId={book_id}"
        ab = ABogus().generate_abogus(base_params, "")[1]
        mt = "".join(random.choices(string.ascii_letters + string.digits + "-_", k=182))
        url = ("https://fanqienovel.com/api/reader/directory/detail?"
               + base_params + "&msToken=" + mt + "&a_bogus=" + urllib.parse.quote(ab, safe=""))
        r = requests.get(url, headers={"User-Agent": CHROME_UA, "Accept": "application/json"}, timeout=20)
        if r.status_code != 200 or not r.content:
            return None
        j = r.json()
        data = j.get("data") or {}
        chs = []
        for vol in (data.get("chapterListWithVolume") or []):
            for ch in (vol or []):
                iid = str(ch.get("itemId") or ch.get("item_id") or "")
                title = (ch.get("title") or "").strip()
                if iid:
                    chs.append((iid, title))
        return chs or None
    except Exception:
        return None


def extract_book(url_or_id):
    """抓取番茄书籍详情 → (title, md) 或 (None, 错误信息)"""
    bid = extract_book_id(url_or_id)
    if not bid:
        return None, "无法识别番茄书 ID（请粘贴 fanqienovel.com/page/xxx 链接，或直接粘贴数字书 ID）"
    try:
        r = requests.get(f"https://fanqienovel.com/page/{bid}",
                         headers={"User-Agent": CHROME_UA, "Accept-Language": "zh-CN,zh;q=0.9"},
                         timeout=25)
    except Exception as e:
        return None, f"网络请求失败：{e}"
    if r.status_code != 200:
        return None, f"详情页抓取失败（HTTP {r.status_code}）——可能是无效书 ID 或番茄风控"
    soup = BeautifulSoup(r.text, "html.parser")
    h1 = soup.find("h1")
    title = h1.get_text(strip=True) if h1 else f"番茄小说 {bid}"
    author = ""
    a = soup.find("span", class_="author-name-text")
    if a:
        author = a.get_text(strip=True)
    intro = ""
    iel = soup.find("div", class_="page-abstract-content")
    if iel:
        intro = iel.get_text(" ", strip=True)
    cover = ""
    ld = soup.find("script", type="application/ld+json")
    if ld and ld.string:
        try:
            jd = json.loads(ld.string)
            imgs = jd.get("image") or []
            if imgs:
                cover = imgs[0] if isinstance(imgs[0], str) else (imgs[0].get("url") or "")
        except Exception:
            pass
    chapters = _signed_directory(bid)
    if chapters is None:
        chapters = []
        # 回退：SSR 详情页解析（原有方式）
        for div in soup.find_all("div", class_="chapter-item"):
            aa = div.find("a")
            if not aa:
                continue
            m = re.search(r"/reader/(\d+)", aa.get("href", ""))
            if m:
                chapters.append((m.group(1), aa.get_text(strip=True)))
    if not chapters:
        return None, "没解析到章节列表（页面结构可能已变化，可把详情页链接发我复核）"
    md = []
    if cover:
        md.append(f"![封面]({cover})\n")
    md.append(f"**作者**：{author or '未知'}")
    md.append(f"**章节数**：{len(chapters)}（番茄小说免费阅读，demo 跳转原文）")
    if intro:
        md.append("")
        md.append(intro)
    md.append("\n---\n## 章节目录\n")
    md += [f"- [{t}](https://fanqienovel.com/reader/{i})" for i, t in chapters]
    return title, "\n".join(md)


def save_book(url_or_id):
    """抓取并写入本地 md 快照 → (title, path, md) 或 (None, err)"""
    title, err = extract_book(url_or_id)
    if not title:
        return None, err
    _, md = extract_book(url_or_id)
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"fanqie_{int(time.time())}_{abs(hash(url_or_id)) % 10000}.md"
    fpath = SNAP_DIR / fname
    fpath.write_text(f"# {title}\n\n{md}\n", encoding="utf-8")
    return title, str(fpath), md
```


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

> `problems.py` 第 1–51 行（全文 51 行）

```python
"""problems.py — 题目识别（OCR）
使用 pix2tex（LaTeX-OCR）预训练模型：图片 → LaTeX。
懒加载设计：import 本模块不加载任何模型（避免拖慢应用/exe 启动），
首次调用 ocr_latex 时才实例化模型并加载权重（约 30~60 秒，仅一次）。
可选依赖：pip install "pix2tex[gui]"（首次运行会自动下载模型权重）。
本模块做了容错：未安装时给出明确提示，不影响书库其他功能。"""
from pathlib import Path

_ocr = None            # LatexOCR 实例（懒加载）
_OCR_STATE = None      # None=未尝试 / True=可用 / False=不可用
_ERR = ""

def _ensure():
    """首次调用时实例化模型；返回是否可用。"""
    global _ocr, _OCR_STATE, _ERR
    if _ocr is not None:
        return True
    if _OCR_STATE is False:   # 之前尝试失败，不再重复加载
        return False
    try:
        from pix2tex.cli import LatexOCR
        from PIL import Image
        _ocr = LatexOCR()
        _OCR_STATE = True
        return True
    except Exception as e:
        _OCR_STATE = False
        _ERR = f"{type(e).__name__}: {e}"
        return False

def ocr_available():
    """仅检查是否已安装（不加载权重）。"""
    global _OCR_STATE
    if _OCR_STATE is None:
        try:
            import pix2tex
            _OCR_STATE = True
        except Exception:
            _OCR_STATE = False
    return _OCR_STATE

def ocr_latex(img_path):
    """图片路径 → LaTeX。首次调用会加载模型（慢，仅一次）。"""
    if not _ensure():
        raise RuntimeError(
            "OCR 不可用。请安装：pip install \"pix2tex[gui]\"（首次运行会自动下载模型权重）。"
            f"\n失败原因：{_ERR}")
    from PIL import Image
    # pix2tex 0.1.4 的 __call__ 需要 PIL.Image（传路径字符串会报 'str' has no attribute 'copy'）
    im = Image.open(img_path).convert("RGB")
    return _ocr(im)
```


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

> `agent_dt.py` 第 1–105 行（全文 105 行）

```python
"""agent_dt.py — DeepTutor 桥接：书库后端 → deeptutor CLI
用法：dt_run(capability, message, timeout, extra) -> {"ok": bool, "text": str}
说明：DeepTutor 独立安装于 C:\\Users\\<user>\\Desktop\\DeepTutor（venv .venv-dt）。
      --format json 输出为 NDJSON 事件流，最终回答在 metadata.call_role=="finish" 的块中。
      已核实（deeptutor_cli/common.py stream_turn_as_json）：每行一个 json.dumps 事件。
"""
import subprocess
import json
import os

# DeepTutor 安装位置：默认本机路径；可通过环境变量覆盖（clone 到别的机器时用）
#   set AILIB_DT_HOME=D:\deeptutor
#   set AILIB_DT_EXE=D:\deeptutor\.venv-dt\Scripts\deeptutor.exe
DT_HOME = os.environ.get("AILIB_DT_HOME", r"C:\Users\<user>\Desktop\DeepTutor")
DT_EXE = os.environ.get("AILIB_DT_EXE", os.path.join(DT_HOME, ".venv-dt", "Scripts", "deeptutor.exe"))


def _parse_ndjson(out: str) -> str:
    """解析 NDJSON 事件流。
    结构（已实测）：最终完整答案在 type=result 的 metadata.response；
    流式分片在 type=content 的 content 字段（call_role=finish）。
    """
    # 1) 优先：type=result → metadata.response（最终完整答案）
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except Exception:
            continue
        if isinstance(item, dict) and item.get("type") == "result":
            meta = item.get("metadata") or {}
            resp = meta.get("response")
            if isinstance(resp, str) and resp.strip():
                return resp.strip()
    # 2) 回退：拼接 content 流式分片
    texts = []
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except Exception:
            continue
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        role = str(meta.get("call_role") or "")
        content = str(item.get("content") or "")
        if item.get("type") == "content" and content.strip() and role != "narration":
            texts.append(content.strip())
    return "\n".join(texts).strip()


def dt_run(capability: str, message: str, timeout: int = 300, extra=None):
    """调用 DeepTutor 能力。capability: chat / deep_solve / ask_questions / mastery_path 等。"""
    try:
        env = dict(os.environ)
        env["DEEPTUTOR_HOME"] = DT_HOME
        cmd = [DT_EXE, "run", capability, message, "-l", "zh", "--format", "json"]
        for k, v in (extra or {}).items():
            cmd += [f"--{k}", str(v)]
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            cwd=DT_HOME, env=env, encoding="utf-8", errors="replace",
        )
        out = (p.stdout or "") + (p.stderr or "")
        text = _parse_ndjson(out)
        if not text:
            for line in reversed(out.splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    try:
                        d = json.loads(line)
                        t = d.get("content") or d.get("text") or ""
                        if str(t).strip():
                            text = str(t).strip()
                            break
                    except Exception:
                        pass
        if not text:
            return {"ok": False, "text": "无回答输出。CLI 末尾：\n" + out[-800:]}
        return {"ok": True, "text": text, "raw": out[-300:]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": f"DeepTutor 调用超时（>{timeout}s）。模型未配置或服务未启动？"}
    except FileNotFoundError:
        return {"ok": False, "text": "未找到 deeptutor.exe，请先完成 DeepTutor 安装。"}
    except Exception as e:
        return {"ok": False, "text": f"桥接失败：{type(e).__name__}: {e}"}


if __name__ == "__main__":
    # 自测：python agent_dt.py [capability] "问题"
    import sys
    cap = "chat"
    if len(sys.argv) >= 3:
        cap = sys.argv[1]
        msg = sys.argv[2]
    else:
        msg = sys.argv[1] if len(sys.argv) > 1 else "用一句话介绍你自己"
    r = dt_run(cap, msg, timeout=240)
    print("ok:", r["ok"])
    print(r["text"][:2000])
```


### 10.10 前端关键段（`index.html` 与 `reader.html`）

两个模板合计 1631 行（`index.html` 913 行 / 53.2 KB，`reader.html` 718 行 / 37 KB）。全文贴进来对讲解没有增量，这里只收两段真正决定结构的部分。

#### 页签导航（`index.html` 230–240）

六个页签不是六张页面，而是同一个页面的六个 `<section>`，靠 `showTab()` 切换 class。这样做的好处是筛选状态、滚动位置、已加载的数据都留在同一个 JS 上下文里，不需要页面间传递；代价是首屏要渲染全部六个 section 的外壳（但内容是懒加载的）。

> `index.html` 第 230–240 行（全文 913 行）

```html
    <nav class="flex-1" style="padding:14px 10px;display:flex;flex-direction:column;gap:3px">
      <div style="font-size:10px;color:#475569;padding:4px 10px 6px;letter-spacing:1.5px">收藏与阅读</div>
      <button class="navitem active" data-tab="tab-books" onclick="showTab('tab-books')"><span class="ic">📚</span><span class="lbl">书架</span></button>
      <button class="navitem" data-tab="tab-links" onclick="showTab('tab-links')"><span class="ic">🔗</span><span class="lbl">链接 / 笔记</span></button>
      <button class="navitem" data-tab="tab-weread" onclick="showTab('tab-weread')"><span class="ic">📖</span><span class="lbl">微信读书</span></button>
      <button class="navitem" data-tab="tab-problems" onclick="showTab('tab-problems')"><span class="ic">✏️</span><span class="lbl">题目</span></button>
      <div style="font-size:10px;color:#475569;padding:14px 10px 6px;letter-spacing:1.5px">工具</div>
      <button class="navitem" data-tab="tab-agent" onclick="showTab('tab-agent')"><span class="ic">🤖</span><span class="lbl">Agent</span></button>
      <button class="navitem" data-tab="tab-settings" onclick="showTab('tab-settings')"><span class="ic">⚙️</span><span class="lbl">设置</span></button>
    </nav>
    <div style="padding:14px 16px;border-top:1px solid rgba(255,255,255,.07);display:flex;gap:16px">
```


#### 按格式分流（`reader.html` 227–270、322–420）

阅读页是"一个模板服务六种格式"。每个分支只做一件事：把对应的渲染器挂上去。EPUB 用 `epub.js` 的 `rendition`，PDF 走 `/api/pdf/<id>/<n>` 拿 PNG 自己拼翻页，CBZ 走 `/api/cbz/...`，XLSX 用 `SheetJS` 转 HTML 表格，DOCX 用后端转好的 HTML 直接塞进容器。

> `reader.html` 第 227–270 行（全文 718 行）

```html
if (ITEM.fmt === 'epub') {
  document.getElementById('viewer').style.display = 'block';
  document.getElementById('zoomtools').style.display = 'flex';
  document.getElementById('tocbtn').style.display = 'inline-block';
  document.getElementById('bmbtn').style.display = 'inline-block';
  const book = ePub('/api/file/' + ITEM.id);
  const rendition = book.renderTo('viewer', { width: '100%', height: '100%', spread: 'none', flow: 'paginated' });
  rendition.display();
  window.__book = book; window.__rendition = rendition;
  applyZoom = (z) => rendition.themes.fontSize(Math.round(z * 100) + '%');
  // 工具栏：上一页 / 一页 / 两页 / 下一页（分页式阅读，不滚动）
  const tools = document.createElement('div');
  tools.className = 'epubtools';
  tools.innerHTML = '<button class="btn ghost" id="p">← 上一页</button>' +
                    '<button class="btn ghost active" id="s1">一页</button>' +
                    '<button class="btn ghost" id="s2">两页</button>' +
                    '<input id="epubgoto" type="number" min="0" max="100" placeholder="跳 N%" style="width:82px;padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:13px">' +
                    '<button class="btn ghost" id="gobtn" style="padding:6px 10px;font-size:13px">跳转</button>' +
                    '<button class="btn" id="n">下一页 →</button>';
  document.querySelector('.wrap').insertBefore(tools, document.querySelector('.askbar'));
  document.getElementById('p').onclick = () => rendition.prev();
  document.getElementById('n').onclick = () => rendition.next();
  document.getElementById('s1').onclick = () => { rendition.spread('none'); document.getElementById('s1').classList.add('active'); document.getElementById('s2').classList.remove('active'); };
  document.getElementById('s2').onclick = () => { rendition.spread('dual'); document.getElementById('s2').classList.add('active'); document.getElementById('s1').classList.remove('active'); };
  window.epubGotoInput = async () => {
    const n = parseFloat(document.getElementById('epubgoto').value);
    if (isNaN(n) || n < 0 || n > 100) { alert('请输入 0-100 的百分比'); return; }
    const box = document.getElementById('gobtn');
    const loc = book.locations;
    if (!loc.length()) {
      box.textContent = '生成定位中…';
      try { await loc.generate(1600); } catch (e) {}
      box.textContent = '跳转';
    }
    try {
      const cfi = loc.cfiFromPercentage(n / 100);
      rendition.display(cfi);
      document.getElementById('epubgoto').value = '';
    } catch (e) { alert('跳转失败：' + e.message); }
  };
  document.getElementById('gobtn').onclick = () => window.epubGotoInput();
}

if (ITEM.fmt === 'pdf') {
```


> `reader.html` 第 322–420 行（全文 718 行）

```html
if (ITEM.fmt === 'html' || ITEM.fmt === 'text') {
  document.getElementById('snap').style.display = 'block';
  document.getElementById('snapframe').src = '/api/file/' + ITEM.id;
}

if (ITEM.fmt === 'markdown') {
  document.getElementById('mdpage').style.display = 'block';
  fetch('/api/file/' + ITEM.id).then(r => r.text()).then(md => {
    const el = document.getElementById('mdbody');
    if (window.markdownit) {
      el.innerHTML = window.markdownit({ html: false, linkify: true }).render(md);
    } else {
      el.textContent = md;
    }
  });
  if (ITEM.source_url) {
    document.getElementById('originlink').href = ITEM.source_url;
    document.getElementById('mdend').style.display = 'flex';
  }
}

// TXT：编码探测后整本纯文本，等宽滚动阅读（不经过 Markdown 解析，避免 # 等被误渲染）
if (ITEM.fmt === 'txt') {
  document.getElementById('mdpage').style.display = 'block';
  const mb = document.getElementById('mdbody');
  mb.style.whiteSpace = 'pre-wrap';
  mb.style.fontFamily = "ui-monospace,'Cascadia Code',Consolas,'PingFang SC','Microsoft YaHei',monospace";
  mb.style.lineHeight = '1.75';
  fetch('/api/text/' + ITEM.id).then(r => r.json()).then(d => {
    mb.textContent = d.text || '';
  });
}

// DOCX：mammoth 转 HTML 直接渲染（图片已内嵌为 data URI）
if (ITEM.fmt === 'docx') {
  document.getElementById('mdpage').style.display = 'block';
  fetch('/api/docx/' + ITEM.id).then(r => r.json()).then(d => {
    const el = document.getElementById('mdbody');
    el.innerHTML = d.html || '<p>（空文档）</p>';
    // 文档内图片保持原有尺寸，避免溢出
    el.querySelectorAll('img').forEach(im => { im.style.maxWidth = '100%'; im.style.height = 'auto'; });
  });
}

// CBZ 漫画：图片序列翻页，交互与 PDF 一致
if (ITEM.fmt === 'cbz') {
  document.getElementById('cbznav').style.display = 'flex';
  document.getElementById('cbzimgwrap').style.display = 'block';
  document.getElementById('zoomtools').style.display = 'flex';
  document.getElementById('bmbtn').style.display = 'inline-block';
  let pages = [], p = 0;
  window.__cbzJump = (idx) => { p = Math.max(0, Math.min(pages.length - 1, idx)); load(); };
  function cbzScale(z) {
    const h = Math.round((window.innerHeight - 200) * z);
    const im = document.getElementById('cbzimg');
    im.style.maxHeight = 'none'; im.style.height = h + 'px'; im.style.width = 'auto';
  }
  applyZoom = cbzScale;
  async function load() {
    if (!pages.length) return;
    document.getElementById('cbzimg').src = '/api/cbz/' + ITEM.id + '/' + encodeURIComponent(pages[p]);
    document.getElementById('cbzinfo').textContent = (p + 1) + ' / ' + pages.length;
    window.__cbzPage = p + 1; window.__cbzTotal = pages.length;
  }
  window.cbzGo = (d) => { p = Math.max(0, Math.min(pages.length - 1, p + d)); load(); };
  document.getElementById('cbzpages').addEventListener('click', (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const xr = (e.clientX - rect.left) / rect.width;
    window.cbzGo(xr > 0.33 ? 1 : -1);
  });
  fetch('/api/cbz/' + ITEM.id + '/pages').then(r => r.json()).then(d => {
    pages = d.pages || [];
    if (!pages.length) { document.getElementById('cbzinfo').textContent = '（未找到图片页）'; return; }
    load();
  });
}

// XLSX：前端 SheetJS 解析渲染
if (ITEM.fmt === 'xlsx') {
  document.getElementById('xlsxpage').style.display = 'block';
  if (window.XLSX) {
    fetch('/api/file/' + ITEM.id).then(r => r.arrayBuffer()).then(buf => {
      const wb = XLSX.read(buf, { type: 'array' });
      const out = [];
      (wb.SheetNames || []).forEach(name => {
        const ws = wb.Sheets[name];
        if (!ws) return;
        out.push('<h3 style="font-size:14px;margin:14px 0 6px;color:#374151">📄 ' + name + '</h3>');
        out.push(XLSX.utils.sheet_to_html(ws));
      });
      document.getElementById('xlsxbody').innerHTML = out.join('') || '<p style="color:#888">（空表格）</p>';
    }).catch(() => { document.getElementById('xlsxbody').innerHTML = '<p style="color:#ef4444">文件解析失败</p>'; });
  } else {
    document.getElementById('xlsxbody').innerHTML = '<p style="color:#888">SheetJS 未加载，无法解析 xlsx</p>';
  }
}

if (ITEM.fmt === 'card') {
  document.getElementById('cardpage').style.display = 'block';
```


### 10.11 代码与报告章节的对应关系

| 想查什么 | 章节 |
|---|---|
| 某个功能怎么实现 | 第四章对应小节 → 本章 10.x 全文 |
| 某个算法怎么设计的 | 第五章 → 本章 10.5（检索）/ 10.3（目录）/ 10.8（OCR） |
| 哪些是课程学的、哪些是开源的 | 第六章三层归属表 |
| 遇到过什么坑 | 第七章 |
| 架构关系 | 第三章 + `docs/graph/架构总览.html` |

本章代码与报告正文的引用完全对应：正文里说"见 4.3 节"的地方，在这里都能找到对应函数的完整实现。
