"""E1 延伸：BM25 与 dense 分数融合、BM25 top-50 + 交叉编码器重排。

复用 bm25_eval 的分词缓存与倒排，评测口径同 evaluate_v2。
产物 data/eval_bm25_adv.json。
"""
import json
import math
import pickle
import time
from array import array
from collections import defaultdict
from pathlib import Path

import faiss
from . import faiss_io
import numpy as np

from .bm25_eval import BOOKF, PAPF, QFILE, TOKS, h, tok_ids, score_one

DATA = Path(__file__).resolve().parents[1] / "data"
IDX = DATA / "index_v2"
OUT = DATA / "eval_bm25_adv.json"
K1, B = 1.2, 0.75
TYPES = ("book", "chapter", "content", "paper_title", "paper_topic")


def build_bm25():
    docs = pickle.load(open(TOKS, "rb"))
    n = len(docs)
    dl = array("I")
    post = defaultdict(lambda: [array("I"), array("H")])
    for did, ids in enumerate(docs):
        dl.append(len(ids))
        cnt = {}
        for t in ids:
            cnt[t] = cnt.get(t, 0) + 1
        for t, c in cnt.items():
            post[t][0].append(did)
            post[t][1].append(c if c < 65535 else 65535)
    avgdl = sum(dl) / max(n, 1)
    idf = {t: math.log(1 + (n - len(p[0]) + 0.5) / (len(p[0]) + 0.5)) for t, p in post.items()}
    return post, idf, dl, avgdl


def bm25_search(qtext, post, idf, dl, avgdl, k=50):
    sc = defaultdict(float)
    for t in tok_ids(qtext):
        p = post.get(t)
        if not p:
            continue
        i_t = idf[t]
        for j in range(len(p[0])):
            d = p[0][j]
            tf = p[1][j]
            sc[d] += i_t * tf * (K1 + 1) / (tf + K1 * (1 - B + B * dl[d] / avgdl))
    return dict(sorted(sc.items(), key=lambda x: -x[1])[:k])


def norm(s):
    if not s:
        return {}
    lo, hi = min(s.values()), max(s.values())
    if hi - lo < 1e-9:
        return {k: 1.0 for k in s}
    return {k: (v - lo) / (hi - lo) for k, v in s.items()}


def fmt(res):
    rows = {t: tuple(np.mean(res[t], axis=0)) for t in TYPES if res.get(t)}
    return rows, float(np.mean([v[0] for v in rows.values()]))


def main():
    t0 = time.time()
    queries = [json.loads(l) for l in open(QFILE, encoding="utf-8")]
    meta = [json.loads(l) for l in open(IDX / "meta.jsonl", encoding="utf-8")]
    post, idf, dl, avgdl = build_bm25()
    print(f"[bm25] terms={len(post)} {time.time()-t0:.0f}s", flush=True)

    faiss_idx = faiss_io.read_index(str(IDX / "dense.faiss"))
    from .embedder import BGE
    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)

    def dense_search(qv, k=50):
        q = np.asarray(qv, dtype=np.float32).reshape(1, -1)
        faiss.normalize_L2(q)
        s, i = faiss_idx.search(q, k)
        return {int(a): float(b) for a, b in zip(i[0], s[0]) if a >= 0}

    raw = []
    for q, dv in zip(queries, dvs):
        raw.append((bm25_search(q["q"], post, idf, dl, avgdl, k=180), dense_search(dv, k=180)))
    print(f"[recall] 130 queries {time.time()-t0:.0f}s", flush=True)

    CONFIGS = [("bm25", None, None), ("bm25+d0.1", "mix", 0.1),
               ("bm25+d0.2", "mix", 0.2), ("bm25+d0.35", "mix", 0.35)]
    result = {}
    print(f"{'method':12s} {'type':12s} {'R@10':>6s} {'MRR':>6s} {'nDCG':>6s}", flush=True)

    def rank(i, kind, param, k):
        b, d = raw[i]
        if kind is None:
            return [x for x in sorted(b, key=lambda x: -b[x])][:k]
        bn, dn = norm(b), norm(d)
        sc = defaultdict(float)
        for key, v in bn.items():
            sc[key] += (1 - param) * v
        for key, v in dn.items():
            sc[key] += param * v
        return [x for x in sorted(sc, key=lambda x: -sc[x])][:k]

    for name, kind, param in CONFIGS:
        res = defaultdict(list)
        for i, q in enumerate(queries):
            r, m, n = score_one(q, rank(i, kind, param, 10), meta, 10)
            res[q["type"]].append((r, m, n))
        rows, avg = fmt(res)
        result[name] = {t: list(v) for t, v in rows.items()}
        result[name]["avg"] = avg
        for t, (r, m, n) in rows.items():
            print(f"{name:12s} {t:12s} {r:6.3f} {m:6.3f} {n:6.3f}", flush=True)
        print(f"{name:12s} {'avg':12s} {avg:6.3f}", flush=True)

    # 重排：对 bm25 top-50 与 bm25+d0.2 top-50
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    del post, idf
    import gc
    del emb
    gc.collect()
    import torch
    torch.cuda.empty_cache()

    from .rerank import Reranker
    rr = Reranker(device="cuda", fp16=True)
    for tag, kind, param in [("bm25", None, None), ("bm25+d0.2", "mix", 0.2)]:
        res = defaultdict(list)
        for i, q in enumerate(queries):
            ids = rank(i, kind, param, 50)
            sc = rr.score(q["q"], [texts[x] for x in ids], batch_size=16, max_length=448)
            order = [ids[j] for j in np.argsort(-sc)][:10]
            r, m, n = score_one(q, order, meta, 10)
            res[q["type"]].append((r, m, n))
        name = f"rerank({tag})"
        rows, avg = fmt(res)
        result[name] = {t: list(v) for t, v in rows.items()}
        result[name]["avg"] = avg
        for t, (r, m, n) in rows.items():
            print(f"{name:18s} {t:12s} {r:6.3f} {m:6.3f} {n:6.3f}", flush=True)
        print(f"{name:18s} {'avg':12s} {avg:6.3f}", flush=True)

    json.dump(result, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"[save] {OUT} {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
