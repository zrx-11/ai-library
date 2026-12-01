"""E2c：章级结构作为重排上下文。

两种重排输入：
  base : 单块文本
  ctx  : 同章前一块末 100 字 + 本块 + 同章后一块首 100 字

检索固定为「书名路由下的书内 BM25+dense 融合 top50」，只比较重排输入。
"""

import io
import json
import pickle
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from .embedder import BGE
from .evaluate_v3_bm25 import build_index, search as bm25_search
from .search import norm_scores
from .rerank import Reranker

DATA = Path(__file__).resolve().parent.parent / "data"
IDX = DATA / "index_v2"
OUT = DATA / "eval_v3_context.json"


def score_one(q, ranking, k=10):
    gold = set(q["gold_chunks"])
    rel = [1 if d in gold else 0 for d in ranking[:k]]
    recall = len([r for r in rel if r]) / max(1, min(len(gold), k))
    mrr = next((1.0 / (i + 1) for i, r in enumerate(rel) if r), 0.0)
    dcg = sum((2 ** r - 1) / np.log2(i + 2) for i, r in enumerate(rel[:k]))
    idcg = sum((2 ** r - 1) / np.log2(i + 2) for i, r in enumerate(sorted(rel, reverse=True)[:k]))
    return recall, mrr, (dcg / idcg if idcg else 0.0)


def fuse(dense, bm, k=50):
    dn, bn = norm_scores(dense), norm_scores(bm)
    sc = defaultdict(float)
    for i, v in bn.items():
        sc[i] += 0.6 * v
    for i, v in dn.items():
        sc[i] += 0.4 * v
    return [x for x in sorted(sc, key=lambda x: -sc[x])][:k]


def main():
    t0 = time.time()
    qs = [q for q in (json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v3.jsonl", encoding="utf-8"))
          if q["type"] == "chapter"]
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    dvecs = np.load(IDX / "dense.npy", mmap_mode="r")
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    post, idf, dl, avgdl = build_index(t0)

    # 同章块序列，按页码排序
    by_ch = defaultdict(list)
    for i, m in enumerate(meta):
        c = (m.get("chapter") or "").strip()
        if c:
            by_ch[(m.get("book", ""), c)].append(i)
    pos_of = {}
    for key, ids in by_ch.items():
        ids.sort(key=lambda x: (meta[x].get("page_start", 0) or 0, x))
        for p, x in enumerate(ids):
            pos_of[x] = (key, p)

    def ctx_text(i, tail=60, head=60):
        key, p = pos_of.get(i, (None, None))
        if key is None:
            return texts[i]
        ids = by_ch[key]
        prev = texts[ids[p - 1]][-tail:] if p > 0 else ""
        nxt = texts[ids[p + 1]][:head] if p + 1 < len(ids) else ""
        return (prev + "\n" if prev else "") + texts[i] + ("\n" + nxt if nxt else "")

    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in qs], batch_size=16, max_length=128)
    del emb
    qn = [np.asarray(v, dtype="float32") / (np.linalg.norm(v) + 1e-9) for v in dvs]

    cands = []
    for qi, q in enumerate(qs):
        books = set(q["gold_books"])
        cand = [i for i in range(len(meta)) if meta[i].get("book") in books]
        dense = {c: float(s) for c, s in zip(cand, np.asarray(dvecs[cand]) @ qn[qi])}
        bll = bm25_search(q, post, idf, dl, avgdl, k=20000)
        bm = {i: 1.0 / (j + 1) for j, i in enumerate(bll) if i in set(cand)}
        cands.append(fuse(dense, bm, 50))
    print("[retrieve] 30 条 %.0fs" % (time.time() - t0), flush=True)

    rr = Reranker(device="cuda", fp16=True)
    rows = []
    for qi, q in enumerate(qs):
        ids = cands[qi]
        sc_base = rr.score(q["q"], [texts[x] for x in ids], batch_size=16, max_length=512)
        sc_ctx = rr.score(q["q"], [ctx_text(x) for x in ids], batch_size=16, max_length=512)
        rb = score_one(q, [ids[j] for j in np.argsort(-sc_base)][:10])
        rc = score_one(q, [ids[j] for j in np.argsort(-sc_ctx)][:10])
        rows.append({"q": q["q"], "R_base": rb[0], "MRR_base": rb[1], "R_ctx": rc[0], "MRR_ctx": rc[1]})
        print("  [%02d] base R=%.2f  ctx R=%.2f" % (qi + 1, rb[0], rc[0]), flush=True)

    def agg(key):
        return round(sum(r[key] for r in rows) / len(rows), 4)

    out = {"n": len(rows),
           "base": {"R": agg("R_base"), "MRR": agg("MRR_base")},
           "ctx": {"R": agg("R_ctx"), "MRR": agg("MRR_ctx")},
           "detail": rows}
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("\n书内平铺 top50 → 重排")
    print("  单块输入  R=%.3f  MRR=%.3f" % (out["base"]["R"], out["base"]["MRR"]))
    print("  同章上下文 R=%.3f  MRR=%.3f" % (out["ctx"]["R"], out["ctx"]["MRR"]))
    print("[done] %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()

