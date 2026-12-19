"""上传文件的正文抽取：PDF / EPUB → UTF-8 纯文本。

为什么单独一层：`rag.incremental` 只认“一行行文字”的 txt，PDF/EPUB 是容器；
上传接口把文件存下来后，先在这一层把正文抽出来，再交给同一条增量流水线。
抽出的文件落到 `data/incoming/extracted/`，命名带路径哈希，避免同名覆盖。

边界：
- PDF 只取文字层，扫描件（没有文字层）会直接报错，不做 OCR；
- EPUB 按 spine 顺序取正文，不做版式还原，脚注会混进正文；
- 章节结构不重建，块前缀里的“章名”对 PDF/EPUB 会退化成空。
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "incoming" / "extracted"
INDEXABLE = (".txt", ".md", ".markdown", ".pdf", ".epub")
MIN_CHARS = 200


def pdf_text(path):
    """PDF → (带页标记的正文, 页数)。只读文字层，不静默入库空书。

    每页前面写一行 `[[PAGE n]]`，让 `rag.incremental.text_to_rows` 能把
    page_start / page_end 落到真实页码；标记本身不会进块文本。
    """
    import pymupdf as fitz

    doc = fitz.open(str(path))
    try:
        parts = []
        chars = 0
        for i, page in enumerate(doc, 1):
            t = page.get_text("text").strip()
            if t:
                parts.append("[[PAGE %d]]\n%s" % (i, t))
                chars += len(t)
        pages = doc.page_count
    finally:
        doc.close()
    text = "\n\n".join(parts)
    return text, {"pages": pages, "chars": chars, "kind": "pdf"}


def epub_text(path):
    """EPUB → (正文, 章节数)。按 spine 顺序，比 get_items() 更接近阅读顺序。"""
    from bs4 import BeautifulSoup
    from ebooklib import epub

    book = epub.read_epub(str(path))
    idmap = {item.get_id(): item for item in book.get_items()}
    parts = []
    for idref, _linear in book.spine:
        item = idmap.get(idref)
        if item is None or item.get_type() != 9:  # ITEM_DOCUMENT
            continue
        text = BeautifulSoup(item.get_content(), "html.parser").get_text(" ", strip=True)
        if text:
            parts.append(text)
    text = "\n\n".join(parts)
    return text, {"pages": len(parts), "chars": len(text), "kind": "epub"}


def _target(src):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha1(str(Path(src).resolve()).encode("utf-8")).hexdigest()[:8]
    stem = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", Path(src).stem)[:40] or "book"
    return OUT_DIR / ("%s__%s.txt" % (stem, h))


def to_text(src, out_dir=None):
    """把任意可入库文件变成 txt 路径；纯文本不复制。

    返回 (txt_path, info)。info 里带 kind / pages / chars / seconds，
    写进热更新状态，报告里的“抽取耗时”就是从这来的。
    """
    import time

    src = Path(src)
    ext = src.suffix.lower()
    if ext not in INDEXABLE:
        raise ValueError("不支持自动入库的格式：%s（支持 %s）" % (ext, " / ".join(INDEXABLE)))
    if ext not in (".pdf", ".epub"):
        return src, {"kind": ext.lstrip("."), "pages": 0, "chars": 0, "seconds": 0.0}

    t0 = time.time()
    text, info = pdf_text(src) if ext == ".pdf" else epub_text(src)
    text = text.strip()
    chars = int(info.get("chars") or len(text))
    if chars < MIN_CHARS:
        raise RuntimeError(
            "%s 只抽出 %d 字，低于 %d 字下限：多半是没有文字层的扫描件，需要先 OCR"
            % (src.name, chars, MIN_CHARS))
    dst = Path(out_dir) / _target(src).name if out_dir else _target(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding="utf-8")
    info.update(seconds=round(time.time() - t0, 1), txt=str(dst))
    return dst, info
