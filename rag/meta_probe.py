"""meta_probe.py — 只读地查索引里有没有某本书

重复上传时要知道：这份内容的块是不是已经在索引里。`meta.jsonl` 是索引
的元数据主表（每行一个块），扫一遍就能按书名计数。只读文件，不碰索引。

先用子串粗筛（`"book": "书名"`），再 json.loads 精确比对，避免书名互为
子串时算错。
"""
import json
import os
from pathlib import Path

IDX = Path(os.environ.get("AILIB_INDEX_DIR") or (Path(__file__).resolve().parent.parent / "data" / "index"))


def count_book(book, meta_path=None):
    """返回该书名在 meta.jsonl 里的块数；文件不存在返回 -1。"""
    if not book:
        return 0
    p = Path(meta_path) if meta_path else IDX / "meta.jsonl"
    if not p.exists():
        return -1
    needle = '"book": "%s"' % book
    n = 0
    with open(p, "r", encoding="utf-8") as f:
        for line in f:
            if needle not in line:
                continue
            try:
                if json.loads(line).get("book") == book:
                    n += 1
            except ValueError:
                continue
    return n


def page_span(book, meta_path=None):
    """该书的页码覆盖范围 (min_page_start, max_page_end)；无块返回 None。"""
    p = Path(meta_path) if meta_path else IDX / "meta.jsonl"
    if not p.exists():
        return None
    needle = '"book": "%s"' % book
    lo, hi = None, None
    with open(p, "r", encoding="utf-8") as f:
        for line in f:
            if needle not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("book") != book:
                continue
            a, b = int(d.get("page_start") or 0), int(d.get("page_end") or 0)
            lo = a if lo is None else min(lo, a)
            hi = b if hi is None else max(hi, b)
    return (lo, hi) if lo is not None else None


if __name__ == "__main__":
    import sys
    import time
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    t0 = time.time()
    print("chunks", count_book(name), "span", page_span(name), "%.2fs" % (time.time() - t0))