"""只对机器命名的 PDF 尝试恢复题名。书架请求不打开 PDF，也不联网。"""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
import re
import unicodedata

_CATALOG = Path(__file__).with_name("arXiv_ids.csv")
_FIELDS = dict(math="数学", cs="计算机科学", phys="物理学", astro="天体物理",
               stat="统计学", bio="生物学", fin="量化金融", econ="经济学",
               eess="电气与信号", nlin="非线性科学")
_PAPER = re.compile(r"(\d{3,5})_([a-z]+)_(\d{4})_(.+)", re.I)
_ARXIV = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z.-]+_\d{7})(?:v\d+)?", re.I)
_HASH = re.compile(r"^(?:[a-f0-9]{16,64}(?:[ _.-]+|$))+", re.I)
_MIT = re.compile(r"mit(\d+)[_.-](\d+[a-z]?)([fs]\d{2})[_-]?(.*)", re.I)
_CODE = re.compile(r"(?:\d+(?:[-_.]\d+)*(?:[-_]notes)?|(?:lecture|notes?|slides?|scan|document|untitled|download|课件|扫描件|未命名)(?:[ _-]?(?:notes|\d+))?)", re.I)
_GENERIC = re.compile(r"(?:untitled|无标题|标题|文档|正文|main|slide[s]?|presentation|reading notes|microsoft (?:word|powerpoint).*|.*\.(?:dvi|tex|docx?|pptx?|pdf))", re.I)


def _clean(s):
    return " ".join(unicodedata.normalize("NFKC", s or "").split())


def _key(s):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", s).lower())


@lru_cache(maxsize=1)
def _catalog():
    try:
        with _CATALOG.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        return rows, {r["arXiv编号"].replace("/", "_").lower(): r for r in rows}
    except (OSError, csv.Error, KeyError, TypeError, UnicodeError, AttributeError):
        return [], {}


def _paper_title(stem):
    rows, ids = _catalog()
    match = _PAPER.fullmatch(stem)
    if not match:
        return _clean(ids.get(stem.lower(), {}).get("标题"))
    number, field, year, suffix = match.groups()
    if not 1 <= int(number) <= len(rows):
        return ""
    row = rows[int(number) - 1]
    # 行号只是候选。避免清单重排、相同序号或恰好同年造成串书。
    title = _clean(row.get("标题"))
    prefix = _key(title)[:12]
    if (row.get("年份") == year and _FIELDS.get(field.lower()) == row.get("领域")
            and len(prefix) >= 8 and prefix in _key(suffix)):
        return title
    return ""


def _usable(text):
    return (3 <= len(text) <= 260 and sum(c.isalpha() for c in text) >= 2
            and not _GENERIC.fullmatch(text) and not _HASH.match(text)
            and not _MIT.fullmatch(text) and not _CODE.fullmatch(text)
            and not re.search(r"@|://|www\.|^arxiv\s*:|^[a-z]:[\\/]|[\x00-\x1f\ufffd]", text, re.I))


def _heading(page):
    """只考虑首页上部横排标题，不把页码、竖排 arXiv 号或一段正文当书名。"""
    import pymupdf
    options = []
    matrix = page.rotation_matrix
    if page.rect.width > page.rect.height * 3:
        return ""  # 极宽的图表上往往只有节点标签。
    header = ""
    for block in page.get_text("dict", flags=0)["blocks"]:
        group = []
        for line in block.get("lines", []):
            dx, dy = line["dir"]
            pos = pymupdf.Rect(line["bbox"]) * matrix
            if dx * matrix.a + dy * matrix.c < .98 or pos.y0 > page.rect.height * .70:
                continue
            spans = line["spans"]
            s = _clean("".join(span["text"] for span in spans))
            if not s:
                continue
            size = max(span["size"] for span in spans)
            if pos.y0 < page.rect.height * .12 and " — " in s and _usable(s):
                header = s.partition(" — ")[0]
            if group and abs(size - group[-1][0]) <= 1 and re.fullmatch(r"[\u3400-\u9fff]{1,2}", s):
                group[-1] = size, group[-1][1] + s
                continue
            if (size < 13 or len(s) > 130 or not _usable(s)
                    or s.endswith(("。", ";", "；")) or s.lower().startswith(("presented by", "•", "✴"))):
                continue
            if group and abs(size - group[-1][0]) > 1:
                options.append(group)
                group = []
            group.append((size, s))
        if group:
            options.append(group)
    if not options:
        return ""
    best = max(options, key=lambda lines: lines[0][0])
    text = " ".join(s for _, s in best)
    if len(best) > 3 or not _usable(text):
        return ""
    if header and re.match(r"^\d+\.\s", text) and _usable(header):
        return header + " · " + text
    if re.fullmatch(r"chapter\s*\d+", text, re.I):
        subtitles = [g[0][1] for g in options if g is not best and g[0][0] >= 18]
        if subtitles:
            text += " · " + " ".join(subtitles[:2])
    else:
        for g in options:
            if g is not best and re.match(r"chap(?:ter|\.)\s*\d+", g[0][1], re.I):
                text += " · " + g[0][1]
                break
    return text if _usable(text) else ""


def _pdf_title(path, base):
    import pymupdf
    with pymupdf.open(path) as doc:
        if doc.needs_pass or not doc.page_count:
            return ""
        meta = _clean((doc.metadata or {}).get("title"))
        if _usable(meta) and meta.casefold() != base.casefold():
            # 共用课程名的分章课件，目录的第一个章名可区分各讲。
            if len(meta) < 32 and len(base) < 18 and not _MIT.fullmatch(base):
                toc = doc.get_toc()
                if toc and toc[0][2] in (1, 2):
                    part = _clean(toc[0][1])
                    if _usable(part) and part.casefold() not in meta.casefold() and len(part) <= 74:
                        return f"{meta} · {part}"
            return meta.replace("_", " ") if " " not in meta else meta
        return _heading(doc[0])


def _fallback(stem, base):
    course = _MIT.fullmatch(base)
    if course:
        dept, subject, term, part = course.groups()
        part = re.sub(r"^lec(?:ture)?(\d+)", r"Lecture \1", part, flags=re.I)
        part = re.sub(r"^ch(\d+)", r"Chapter \1", part, flags=re.I)
        return f"MIT {dept}.{subject.upper()} {term.upper()} {part.replace('_', ' ')}".strip()
    if stem != base:
        if len(base) < 2 or not any(c.isalpha() for c in base) or re.fullmatch(r"\d{8,}_.", base):
            return "未题名文档 · " + stem[:8]
        return _clean(base.replace("_", " "))
    return stem


def pdf_title(path, stem, category=""):
    """原名可读时原样保留。返回书架题名，文件名、文件内容和路径不变。"""
    base = _HASH.sub("", stem)
    if _PAPER.fullmatch(base) or _ARXIV.fullmatch(base):
        paper = _paper_title(base)
        if paper:
            return paper
        if _PAPER.fullmatch(base):
            return _fallback(stem, base)
    elif not (base != stem or _MIT.fullmatch(base) or _CODE.fullmatch(base)
              or ("课程讲义" in category and re.fullmatch(r"[a-zA-Z0-9_]+", base))):
        return stem
    try:
        title = _pdf_title(path, base)
    except Exception:  # 损坏、加密或缺少文本层的单份文档不能中断整批导入。
        title = ""
    if title:
        if re.search(r"_(?:v\d+|hd)$", base, re.I):
            title += " · " + base.rsplit("_", 1)[-1].upper()
        return title
    return _fallback(stem, base)


def course_labels(root):
    """只提取本地清单里的课程名，忽略用户名和其它路径片段。"""
    labels = {}
    try:
        with (root / "_清单" / "书目.csv").open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                cat, name = row.get("分类") or "", row.get("文件名") or ""
                if "课程讲义" not in cat or not re.fullmatch(r"\d+_\d+\.pdf", name, re.I):
                    continue
                source = (row.get("来源路径") or "").replace("\\", "/")
                course = re.search(r"/notes/[^/]+__([a-zA-Z0-9]+(?:-[a-zA-Z0-9]+){2,})/slides/", source)
                if course and source.endswith("/" + name):
                    labels[(cat, name)] = course[1].replace("-", " ")
    except (OSError, UnicodeError, csv.Error):
        pass
    return labels


def mount_title(path, category, old, size, mtime, labels=None):
    """只升级原本用文件名的挂载 PDF。已经识别过的书只在文件有变化时重读。"""
    if path.suffix.lower() != ".pdf":
        return None
    if old:
        if old["source"] != "mount" or old["type"] != "book" or old["title_manual"]:
            return None
        if old["file_title"]:
            if old["size"] == size and old["mtime"] == mtime:
                return None
        elif old["title"] and old["title"] != path.stem:
            return None
    title = pdf_title(path, path.stem, category)
    course = (labels or {}).get((category, path.name))
    if course and not title.startswith(course):
        title = course + " · " + title.replace("_", "-")
    if title == path.stem and (not old or old["title"]):
        return None
    return title if not old or title != old["title"] else None
