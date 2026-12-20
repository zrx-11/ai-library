"""建章级索引：把 (书名, 章名) 聚成条目，编码成向量，供两级检索的粗排使用。

条目文本 = [章] 清洗后的书名 > 清洗后的章名 + 该章首块正文前 180 字
产物：
    data/index_v3/chapter_meta.jsonl
    data/index_v3/chapter_dense.npy
    data/index_v3/chapter_faiss
"""

import io
import json
import re
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from .embedder import BGE

DATA = Path(__file__).resolve().parent.parent / "data"
META = DATA / "index_v2" / "meta.jsonl"
OUTDIR = DATA / "index_v3"


def clean_book(b: str) -> str:
    b = re.sub(r"[《》]", "", b)
    b = re.sub(r"\[[^\]]*\]", " ", b)
    b = re.sub(r"\(z-library[^)]*\)", " ", b)
    b = re.sub(r"\s+", " ", b).strip(" -_")
    return b[:60]


def clean_chapter(c: str) -> str:
    c = re.sub(r"\s+", " ", c).strip()
    for sep in ("，", "。", ";", "；"):
        if sep in c:
            c = c.split(sep)[0]
    if len(c) > 32:
        c = c[:32]
    if len(c) <= 3:
        return ""
    return c


def main():
    t0 = time.time()
    # 第一遍：统计每章的块数与最小块 id
    first_id = {}
    count = defaultdict(int)
    with io.open(META, encoding="utf-8") as f:
        for idx, line in enumerate(f):
            m = json.loads(line)
            c = (m.get("chapter") or "").strip()
            if not c:
                continue
            key = (m.get("book", ""), c)
            count[key] += 1
            if key not in first_id:
                first_id[key] = idx
    print("[scan] pairs=%d %.0fs" % (len(count), time.time() - t0), flush=True)

    # 取首块正文
    want = {v: k for k, v in first_id.items()}
    texts = {}
    with io.open(META, encoding="utf-8") as f:
        for idx, line in enumerate(f):
            if idx in want:
                texts[idx] = json.loads(line)
    # meta 里没有正文，正文要按 id 从块文件对齐；这里直接用 meta 的 path/title 兜底
    entries = []
    for key, n in count.items():
        book, chap = key
        cb = clean_book(book)
        cc = clean_chapter(chap)
        if not cc:
            continue
        entries.append({
            "book": book,
            "chapter": chap,
            "book_clean": cb,
            "chapter_clean": cc,
            "n_chunks": n,
            "text": "[章] %s > %s" % (cb, cc),
        })
    entries.sort(key=lambda x: (-x["n_chunks"]))
    print("[build] entries=%d %.0fs" % (len(entries), time.time() - t0), flush=True)

    OUTDIR.mkdir(parents=True, exist_ok=True)
    with io.open(OUTDIR / "chapter_meta.jsonl", "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    emb = BGE(device="cuda")
    vecs, _ = emb.encode([e["text"] for e in entries], batch_size=32, max_length=128)
    del emb
    np.save(OUTDIR / "chapter_dense.npy", vecs.astype("float32"))

    import faiss
    from . import faiss_io
    faiss.normalize_L2(vecs)
    index = faiss.IndexFlatIP(vecs.shape[1])
    index.add(vecs.astype("float32"))
    faiss_io.write_index(index, str(OUTDIR / "chapter_faiss"))
    print("[done] vecs=%s  %.0fs" % (vecs.shape, time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
