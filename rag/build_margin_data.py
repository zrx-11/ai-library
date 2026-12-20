"""E3 数据构造 v2：只保留正样本可靠的对。

正样本来源：
  1. gold_chunks 在 top-100 内
  2. 否则 gold_books 对应书/论文的块在 top-100 内
  3. 都没有 → 该 query 跳过，不参与训练
"""

import ast
import io
import json
import pickle
import time
from pathlib import Path

import faiss
from . import faiss_io
import numpy as np

from .embedder import BGE
from .rerank import Reranker

DATA = Path(__file__).resolve().parent.parent / "data"
IDX = DATA / "index_v2"
OUT = DATA / "train_margin_v2.jsonl"


def as_list(v):
    if isinstance(v, str):
        try:
            return ast.literal_eval(v)
        except Exception:
            return []
    return list(v or [])


def main():
    t0 = time.time()
    qs = [json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v2.jsonl", encoding="utf-8")]
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    index = faiss_io.read_index(str(IDX / "dense.faiss"))

    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in qs], batch_size=16, max_length=128)
    del emb

    K = 100
    cands = []
    for i in range(len(qs)):
        qv = np.asarray(dvs[i], dtype="float32").reshape(1, -1)
        faiss.normalize_L2(qv)
        _, I = index.search(qv, K)
        cands.append([int(x) for x in I[0]])

    rr = Reranker(device="cuda", fp16=True)
    rows, skipped = [], []
    for qi, q in enumerate(qs):
        ids = cands[qi]
        gold_chunks = set(as_list(q.get("gold_chunks")))
        gold_books = set(as_list(q.get("gold_books")))
        if gold_chunks:
            pos_ids = [x for x in ids if x in gold_chunks]
        elif gold_books:
            pos_ids = [x for x in ids if meta[x].get("book") in gold_books]
        else:
            pos_ids = []
        if not pos_ids:
            skipped.append(q["q"])
            continue
        scs = np.asarray(rr.score(q["q"], [texts[x] for x in ids], batch_size=32, max_length=448))
        neg_ids = [ids[int(j)] for j in np.argsort(scs)[:5]]
        neg_ids = [n for n in neg_ids if n not in pos_ids][:5]
        if not neg_ids:
            skipped.append(q["q"])
            continue
        t_pos = max(float(scs[ids.index(p)]) for p in pos_ids)
        rows.append({
            "q": q["q"], "type": q.get("type", "-"),
            "pos": pos_ids[:3], "negs": neg_ids,
            "t_pos": round(t_pos, 4),
            "t_negs": [round(float(scs[ids.index(n)]), 4) for n in neg_ids],
        })
        if (qi + 1) % 20 == 0:
            print("  %d/130  有效=%d 跳过=%d  %.0fs" % (qi + 1, len(rows), len(skipped), time.time() - t0), flush=True)

    with io.open(OUT, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    margins = np.asarray([r["t_pos"] - max(r["t_negs"]) for r in rows])
    by_type = {}
    for r in rows:
        by_type[r["type"]] = by_type.get(r["type"], 0) + 1
    print("\n[done] 有效=%d 跳过=%d  %.0fs" % (len(rows), len(skipped), time.time() - t0))
    print("按类型：%s" % by_type)
    print("教师 margin: min=%.3f 中位=%.3f max=%.3f" % (
        margins.min(), float(np.median(margins)), margins.max()))
    print("margin<=0 = %d" % int((margins <= 0).sum()))


if __name__ == "__main__":
    main()
