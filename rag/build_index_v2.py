"""构建 v2 统一索引：书籍块 + 论文块，meta 带 type/cat/title。"""
import json
import pickle
import time
from pathlib import Path

import faiss
from . import faiss_io
import numpy as np

from . import config
from .embedder import BGE

DATA = Path(__file__).resolve().parent.parent / "data"
CHUNK_FILES = [DATA / "corpus" / "book_chunks_v2.jsonl",
               DATA / "corpus" / "paper_chunks.jsonl"]
OUT = DATA / "index_v2"


def load_chunks():
    rows = []
    for f in CHUNK_FILES:
        if not f.exists():
            print(f"[skip] {f}", flush=True)
            continue
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                rows.append(json.loads(line))
        print(f"[load] {f.name} total={len(rows)}", flush=True)
    return rows


def build(device="cuda", limit=None, out_dir=None, lora_path=None):
    rows = load_chunks()
    if limit:
        rows = rows[:limit]
    n = len(rows)
    print(f"[index] chunks={n}", flush=True)

    out = Path(out_dir) if out_dir else OUT
    out.mkdir(parents=True, exist_ok=True)
    emb = BGE(device=device, lora_path=lora_path)

    dense = np.zeros((n, emb.dim), dtype=np.float32)
    lexical = []
    t0 = time.time()
    for i in range(0, n, config.EMBED_BATCH):
        batch = [r["text"] for r in rows[i:i + config.EMBED_BATCH]]
        d, lex = emb.encode(batch, batch_size=config.EMBED_BATCH, max_length=config.MAX_LEN)
        dense[i:i + len(batch)] = d
        lexical.extend(lex)
        done = min(i + config.EMBED_BATCH, n)
        if done % 2048 < config.EMBED_BATCH:
            el = time.time() - t0
            print(f"  {done}/{n} {done / max(el, 1):.1f}/s", flush=True)

    np.save(out / "dense.npy", dense)
    with open(out / "lexical.pkl", "wb") as f:
        pickle.dump(lexical, f, protocol=4)
    index = faiss.IndexFlatIP(emb.dim)
    index.add(dense)
    faiss_io.write_index(index, str(out / "dense.faiss"))

    with open(out / "meta.jsonl", "w", encoding="utf-8") as f:
        for i, r in enumerate(rows):
            f.write(json.dumps({
                "id": i, "type": r.get("type", "book"), "cat": r.get("cat", ""),
                "book": r.get("book") or r.get("title", ""),
                "title": r.get("title", ""), "year": r.get("year", ""),
                "chapter": r.get("chapter", ""),
                "page_start": r.get("page_start", 0), "page_end": r.get("page_end", 0),
                "chunk_type": r.get("chunk_type", ""),
            }, ensure_ascii=False) + "\n")

    print(f"[index] done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    import sys
    lim = int(sys.argv[1]) if len(sys.argv) > 1 else None
    build(limit=lim)
