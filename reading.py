"""书架阅读、研读台和阅读问答共用的原文读取。仅在用户选中材料后读取。"""
from __future__ import annotations

import re
from pathlib import Path, PureWindowsPath

BOOK_FORMATS = ("pdf", "txt", "md", "markdown", "epub", "docx")
MAX_CHARS = 500_000
MAX_PAGES = 600


def supported(item):
    if not item:
        return False
    if item["type"] == "book":
        return item["fmt"] in BOOK_FORMATS
    return item["type"] in ("note", "link", "problem") and item["fmt"] != "card"


def read_archive(item):
    """移动书库后从当前数据目录找回文章，重名时核对正文，最后使用库内副本。"""
    import paths
    stored = (item.get("content") or "").strip()
    raw = item.get("path") or ""
    old = PureWindowsPath(raw)
    candidates = []
    if (old.parent.name in ("snapshots", "annotations")
            and old.suffix.lower() in (".md", ".markdown")):
        folder = paths.DATA_ROOT / old.parent.name
        moved = folder / old.name
        if not moved.is_symlink() and not folder.is_symlink():
            candidates.append(moved)
    if raw:
        candidates.append(Path(raw))
    for path in dict.fromkeys(candidates):
        try:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError, ValueError):
            continue
        if not text.strip():
            continue
        if path != Path(raw):
            # 短笔记也可能与其它快照同名，不按文件名猜测内容。
            body = re.sub(r"\A# [^\n]*\n+", "", text, count=1).strip()
            if not stored or not any(part == stored or (len(stored) >= 256 and part.startswith(stored))
                                     for part in (text.strip(), body)):
                continue
        return text, "snapshot"
    if stored:
        return stored, "saved"
    return "", "missing"


def _page_number(value):
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,7}", value):
        return int(value)
    raise ValueError("请输入从 1 开始的 PDF 实际页码。")


def _pdf_pages(path, start=None, end=None):
    """按物理页提取，空白页不生成段落，也不改变后续页码。"""
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        if doc.needs_pass:
            raise ValueError("请先使用已解锁的 PDF。")
        if start is None and end is None:
            first, last = 1, len(doc)
        else:
            first = _page_number(start)
            last = first if end is None else _page_number(end)
        if not first <= last <= len(doc):
            raise ValueError(f"全书共 {len(doc)} 页，请检查起止页码和顺序。")
        if last - first + 1 > MAX_PAGES:
            raise ValueError("一次最多导入 600 页，请填写起止页码。")
        pages, size = [], 0
        for number in range(first, last + 1):
            text = doc[number - 1].get_text().strip()
            size += len(text)
            if size > MAX_CHARS:
                raise ValueError("正文超过 50 万字，请缩小页码范围。")
            if text:
                pages.append({"page": number, "text": text})
        if not pages:
            raise ValueError("所选页面没有可提取的文字。可换页，或先对扫描件做 OCR。")
        return pages


def material(item, start=None, end=None):
    """返回 [(实际页码, 正文)] 对应的字典和读取来源。0 表示无物理页码。"""
    if not item:
        raise ValueError("书目不存在。")
    if not supported(item):
        raise ValueError("此条目没有可研读的本地正文。")
    fmt, kind = item["fmt"], item["type"]
    ranged = start is not None or end is not None
    if ranged and (kind != "book" or fmt != "pdf"):
        raise ValueError("仅 PDF 书籍可指定页码。")
    if kind in ("note", "link") and fmt in ("markdown", "md"):
        text, source = read_archive(item)
    elif kind != "book":
        text, source = item.get("content") or "", "saved"
    else:
        import books
        source = "file"
        path = Path(item.get("path") or "")
        if not path.is_file():
            raise ValueError("文件已移动或删除，请先在书架核对原件。")
        if not ranged and path.stat().st_size > 80 * 1024 ** 2:
            raise ValueError("文件超过 80 MB。PDF 可按页导入，其他文件请选取章节。")
        if fmt == "pdf":
            return _pdf_pages(path, start, end), source
        if fmt == "epub":
            text = "\n\n".join(c["text"] for c in books.extract_epub(str(path))[2])
        elif fmt == "docx":
            from bs4 import BeautifulSoup
            text = BeautifulSoup(books.docx_to_html(str(path)), "html.parser").get_text("\n\n")
        else:
            text = books.read_text(path, max_chars=MAX_CHARS + 1)
    if len(text) > MAX_CHARS:
        raise ValueError("正文超过 50 万字，请选取所需章节。")
    if not text.strip():
        raise ValueError("没有可提取的正文，请检查原件或已保存的副本。")
    return [{"page": 0, "text": text}], source


def _terms(query):
    # 先保留连续原句，再用汉字双字、外文单词找近似段。只做字面匹配。
    words = set()
    for token in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", query.casefold()):
        if token.isascii() or len(token) <= 2:
            words.add(token)
        else:
            words.update(token[i:i+2] for i in range(len(token) - 1))
    return words


def evidence(item, pages, query, *, for_answer=False, limit=4):
    """在指定材料内选原文，绝不拿别的书填空。片段是原字符串切片，可逐字复核。"""
    query = query.strip().casefold()[:200]
    words = _terms(query)
    candidates = []
    for page in pages:
        body = page["text"]
        # 每个窗口保留 200 字重叠，覆盖跨界的短句；最后再去除高度重合的结果。
        for offset in range(0, len(body), 400):
            passage = body[offset:offset + 600]
            hay = passage.casefold()
            full = bool(query and query in hay)
            hits = sum(word in hay for word in words)
            if full or hits:
                candidates.append((full, hits, page["page"], offset, passage))
            if offset + 600 >= len(body):
                break
    # “概括本文”等问题常与原文没有共同词项。只在明确请求模型时允许附短文全文。
    if for_answer and sum(len(p["text"]) for p in pages) <= 2400:
        candidates = [(False, 0, p["page"], 0, p["text"]) for p in pages]
    candidates.sort(key=lambda c: (c[0], c[1]), reverse=True)
    result = []
    for full, hits, page, offset, passage in candidates:
        if any(p["page"] == page and abs(p["offset"] - offset) < 600 for p in result):
            continue
        result.append({"id": item["id"], "title": item["title"] or "未命名",
                       "page": page, "offset": offset, "snippet": passage,
                       "match": "phrase" if full else "terms" if hits else "body"})
        if len(result) == limit:
            break
    return result


def context(rows):
    """生成提示词时保留原题名、页码和定位。正文是待核对的材料。"""
    parts = []
    for n, row in enumerate(rows, 1):
        page = f"第 {row['page']} 页，" if row["page"] else ""
        parts.append(f"〔{n}〕《{row['title']}》{page}第 {row['offset'] + 1} 字起\n{row['snippet']}")
    return "\n\n".join(parts)


