"""构建三表征索引：dense 向量 + 稀疏词权重 + 块元数据。"""
import json
import os
import pickle
import time

import faiss
from . import faiss_io
import numpy as np

from pathlib import Path

from . import config
from .embedder import BGE


def load_chunks():
    rows = []
    with open(config.CHUNKS, encoding="utf-8") as f:
        for line in f:
            rows.append(json.loads(line))
    return rows


def build(device="cuda", limit=None, out_dir=None, lora_path=None):
    rows = load_chunks()
    if limit:
        rows = rows[:limit]
    n = len(rows)
    print(f"[index] chunks={n}", flush=True)

    out = Path(out_dir) if out_dir else config.INDEX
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
        if done % 1024 < config.EMBED_BATCH:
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
                "id": i, "book": r["book"], "chapter": r["chapter"],
                "page_start": r["page_start"], "page_end": r["page_end"],
            }, ensure_ascii=False) + "\n")

    print(f"[index] done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    import sys

    lim = int(sys.argv[1]) if len(sys.argv) > 1 else None
    build(limit=lim)

