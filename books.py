"""books.py — 本地电子书解析（EPUB / PDF / TXT / DOCX / CBZ / XLSX）
借鉴 Kavita 的「按格式分阅读器」思路：
- EPUB → 浏览器 epub.js 渲染（前端做）
- PDF  → 后端用 PyMuPDF 渲染页面为图片，前端翻页
- TXT  → 编码探测（charset-normalizer）后整本转纯文本，前端滚动阅读
- DOCX → mammoth 转 HTML 并缓存，前端直接渲染
- CBZ  → zipfile 列出图片页，前端图片翻页
- XLSX → 前端 SheetJS 解析渲染（后端只透传文件）"""
import re
import tempfile
import sys
import hashlib
import zipfile
import mimetypes
from pathlib import Path

import paths
import pymupdf as fitz  # PyMuPDF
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
    source = Path(path).resolve()
    st = source.stat()
    version = f"{source}|{st.st_size}|{st.st_mtime_ns}|{dpi}"
    key = hashlib.sha256(version.encode()).hexdigest()[:24]
    with fitz.open(str(source)) as doc:
        total = len(doc)
        if not total or doc.needs_pass:
            raise ValueError("PDF 为空或需要密码")
        page = max(0, min(page, total - 1))
        out = paths.DATA_ROOT / f"_pdf_{key}_{page}.png"
        if out.is_file():
            return str(out), total
        pix = doc[page].get_pixmap(dpi=dpi)
    # 先写完整 PNG，避免并发请求读到半张图片。
    with tempfile.NamedTemporaryFile(dir=out.parent, suffix=".png", delete=False) as f:
        tmp = Path(f.name)
    try:
        pix.save(str(tmp))
        try:
            tmp.replace(out)
        except PermissionError:
            if not out.is_file():
                raise
    finally:
        tmp.unlink(missing_ok=True)
    return str(out), total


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
        from book_titles import pdf_title
        return "book", "pdf", pdf_title(path, base, Path(path).parent.name)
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
    try:
        # 先严格识别 UTF-8，避免很短的中文笔记被统计探测误判。
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = raw.decode("utf-16")
        else:
            text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        guess = from_bytes(raw).best()
        text = raw.decode(guess.encoding if guess else "utf-8", errors="replace")
    if max_chars is not None and len(text) > max_chars:
        text = text[:max_chars] + "\n\n……（文件过长，已截断显示前 %d 字符）" % max_chars
    return text


# ---------- DOCX：mammoth → HTML（缓存） ----------
def docx_to_html(path, cache_dir=None):
    """DOCX → HTML。转换结果按文件大小+mtime 缓存，避免重复转换。"""
    import mammoth
    cache_dir = cache_dir or (paths.DATA_ROOT / "cache")
    cache_dir.mkdir(parents=True, exist_ok=True)
    st = Path(path).stat()
    key = hashlib.sha256(f"{Path(path).resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()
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
            if p.suffix.lower() == ".pdf" and size:
                from book_titles import mount_title
                old = db.get_item(old_id)
                title = mount_title(p, p.parent.name, old, size, mtime) if old else None
                if title is not None:
                    db.refresh_title(old_id, old["title"], title, p.stem)
            db.update_item(old_id, size=size, mtime=mtime)
            updated += 1
            continue
        type_, fmt, title = probe(str(p), orig_name=p.name)
        tags = p.parent.name or "挂载"
        db.add_item(type_, title, fmt, abs_p, "", tags=tags, source="mount",
                    abs_path=abs_p, size=size, mtime=mtime,
                    file_title=p.stem if fmt == "pdf" and title != p.stem else None)
        added += 1
    return {"found": len(found), "added": added, "updated": updated}
