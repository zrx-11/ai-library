"""book_files.py — 书名折回原书文件

索引里只存书名，没有路径。想从检索结果直接翻到原书那一页，得先把书名
折回磁盘上的文件：扫一遍书库目录，建「规范化书名 → 文件路径」的表，
缓存在 data/book_files.json；书库目录的修改时间变了才重建。

文件名有两种：`《书名》[译者][出版社][ISBN][年][P页]` 和裸书名。取书名时
优先抠《》，没有书名号就切掉第一个 `[`。
"""
import json
import os
import re
import time
import unicodedata
from pathlib import Path

import paths

BOOK_DIR = Path(os.environ.get("AILIB_BOOK_DIR") or r"D:\library\书库")
CACHE = paths.DATA_ROOT / "book_files.json"
EXTS = {".pdf", ".epub", ".txt", ".docx", ".doc", ".md"}
_SUFFIX = re.compile(r"(书签带目录|扫描版|高清版|完整版|中文版|第[一二三四五六七八九十0-9]+版)$")

_lock_state = {"map": None, "root_mtime": None, "file_mtime": None}


def norm(s):
    """去标点、去空格、统一全半角，只留下能比的字。"""
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(r"[\s\-_·,，。：:；;、()（）\[\]【】《》'\"“”‘’!！?？/\\|]", "", s)


def _title_of(path):
    base = os.path.splitext(os.path.basename(path))[0]
    m = re.match(r"《(.+?)》", base)
    if m:
        return m.group(1)
    # 书库里的文件常带 `-476` 这种编号后缀，剥掉再比
    return re.sub(r"-\d{1,4}$", "", re.split(r"\[", base)[0])


def _root_mtime():
    try:
        return BOOK_DIR.stat().st_mtime
    except OSError:
        return None


def build(force=False):
    """扫目录重建映射，返回 {norm书名: 绝对路径}。"""
    rm = _root_mtime()
    if not force and _lock_state["map"] is not None and _lock_state["root_mtime"] == rm:
        return _lock_state["map"]

    table = {}
    if BOOK_DIR.is_dir():
        for root, _, names in os.walk(BOOK_DIR):
            for n in names:
                if os.path.splitext(n)[1].lower() not in EXTS:
                    continue
                p = os.path.join(root, n)
                key = norm(_title_of(p))
                if key and key not in table:
                    table[key] = p
    _lock_state["map"] = table
    _lock_state["root_mtime"] = rm
    _lock_state["file_mtime"] = time.time()

    try:
        json.dump({"version": 1, "root": str(BOOK_DIR), "built_at": int(time.time()),
                   "n": len(table), "map": table},
                  open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    except OSError:
        pass
    return table


def _lookup(table, key):
    """先精确，再剥版本后缀。"""
    if not key:
        return None
    p = table.get(key)
    if p and os.path.exists(p):
        return p
    k2 = _SUFFIX.sub("", key)
    if k2 and k2 != key:
        p = table.get(k2)
        if p and os.path.exists(p):
            return p
    return None


def _from_db(book):
    """上传文件是 UUID 命名，文件名里没有书名；回 items 表按标题找路径。

    只认 type=book、路径存在、扩展名在 EXTS 里的记录。书库目录优先，
    这里只是兜底，所以放在 `_lookup` 失败之后调用。
    """
    targets = {norm(book), norm(_title_of(book))}
    targets.discard("")
    if not targets:
        return None
    try:
        import db
        rows = db.list_items("book")
    except Exception:
        return None
    for row in rows:
        p = row.get("path") or ""
        if not p or os.path.splitext(p)[1].lower() not in EXTS or not os.path.exists(p):
            continue
        t = norm(row.get("title") or "")
        if t and t in targets:
            return p
    # 标题带副标题/版本后缀时，退一步做包含匹配，仍要求长度 >= 4
    for cand in targets:
        if len(cand) < 4:
            continue
        for row in rows:
            p = row.get("path") or ""
            if not p or os.path.splitext(p)[1].lower() not in EXTS or not os.path.exists(p):
                continue
            t = norm(row.get("title") or "")
            if t and (cand in t or t in cand):
                return p
    return None


def resolve(book):
    """书名 → {"path", "ext", "name"}；找不到返回 None。

    索引里有两种 book 写法：裸书名，以及整个文件名《书名》[译者][出版社]…
    两种都按「原样 → 抠书名 → 剥后缀 → 包含」四步试；书库目录找不到时，
    再回 items 表找上传件（上传件用 UUID 命名，文件名折不出书名）。
    """
    if not norm(book):
        return None
    table = build()

    p = _lookup(table, norm(book)) or _lookup(table, norm(_title_of(book)))
    if not p:
        for cand in (norm(_title_of(book)), norm(book)):
            if len(cand) >= 4:
                for k, v in table.items():
                    if cand in k and os.path.exists(v):
                        p = v
                        break
            if p:
                break
    if not p:
        p = _from_db(book)
    if not p:
        return None
    return {"path": p, "ext": os.path.splitext(p)[1].lower(), "name": os.path.basename(p)}


def stats():
    table = build()
    return {"root": str(BOOK_DIR), "files": len(table),
            "built_at": (_lock_state["file_mtime"] or 0)}
