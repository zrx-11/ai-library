"""corpus_shelf.py — 把语料库里的电子书与论文登记到书架（引用式，不复制文件）。

语料库目录默认取 book_files.BOOK_DIR（即 语料库\\书库，可用 AILIB_BOOK_DIR 覆盖）。
导入后在 items 表中生成 type=book、source=mount 的条目：
- path / abs_path 指向原文件，书架按原路径阅读；
- tags 取顶层分类目录（如 02_数学、10_论文），用于书架分类筛选与搜索；
- 以 abs_path 去重，旧版以文件名登记的 PDF 可补全题名，保留手改书名。

论文优先匹配本地清单，仅为疑似机器文件名的 PDF 读取元数据和首页。
所有文件探测在写事务前完成，阅读和封面仍走原有按需路径。
"""
from __future__ import annotations

import os
from pathlib import Path

import book_files
from book_titles import course_labels, mount_title
import db

SUPPORTED_EXTS = {".pdf", ".epub"}
SKIP_DIR_NAMES = {"_清单"}


def corpus_root() -> Path:
    return Path(book_files.BOOK_DIR)


def _iter_files(root: Path):
    if not root.is_dir():
        return
    for cur, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIR_NAMES)
        for name in sorted(files):
            p = Path(cur) / name
            if p.suffix.lower() in SUPPORTED_EXTS:
                yield p


def _category(p: Path, root: Path) -> str:
    try:
        rel = p.relative_to(root)
    except ValueError:
        return "语料库"
    return rel.parts[0] if len(rel.parts) > 1 else "语料库"


def import_corpus(root=None, *, titles_only=False) -> dict:
    """扫描语料库并把电子书 / 论文写入书架，返回统计。"""
    root = Path(root) if root else corpus_root()
    if not root.is_dir():
        return {"ok": True, "root": str(root), "found": 0, "added": 0,
                "updated": 0, "retitled": 0, "categories": {}, "msg": "语料库目录不存在"}
    files = list(_iter_files(root))
    labels = course_labels(root)
    counts = {}
    added = updated = retitled = 0
    c = db.conn()
    try:
        existing = {
            row["abs_path"]: row
            for row in c.execute(
                "SELECT id, type, source, title, file_title, title_manual, size, mtime, abs_path FROM items "
                "WHERE abs_path IS NOT NULL AND abs_path != ''"
            ).fetchall()
        }
        changes = []
        for p in files:
            abs_p = str(p)
            old = existing.get(abs_p)
            if titles_only and not old:
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            cat = _category(p, root)
            counts[cat] = counts.get(cat, 0) + 1
            title = mount_title(p, cat, old, st.st_size, st.st_mtime, labels)
            if not titles_only or title:
                changes.append((p, old, cat, title, st))
        for p, old, cat, title, st in changes:
            if old:
                if title:
                    retitled += db.refresh_title(old["id"], old["title"], title, p.stem, c)
                if not titles_only:
                    c.execute("UPDATE items SET size=?, mtime=? WHERE id=?",
                              (st.st_size, st.st_mtime, old["id"]))
                    updated += 1
            else:
                abs_p = str(p)
                fmt = p.suffix.lower().lstrip(".") or "file"
                c.execute(
                    "INSERT INTO items(type,title,fmt,path,content,tags,source_url,"
                    "source,abs_path,size,mtime,file_title) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("book", title or p.stem, fmt, abs_p, "", cat, "", "mount", abs_p,
                     st.st_size, st.st_mtime, p.stem if title else None),
                )
                retitled += int(bool(title))
                added += 1
        c.commit()
    finally:
        c.close()
    return {"ok": True, "root": str(root), "found": len(files),
            "added": added, "updated": updated, "retitled": retitled,
            "categories": dict(sorted(counts.items()))}
