"""E1：新集（v3，90 条真实感）上的三路检索与融合对照。

路数：
    dense（bge-m3 稠密）
    sparse（bge-m3 学习型稀疏）
    bm25（jieba + 自实现倒排）
    融合：bm25+dense 0.6/0.4、0.4/0.6、rrf(bm25,dense)、rrf(dense,sparse)
    重排：sparse top-50、bm25+dense(0.6/0.4) top-50 过 bge-reranker-v2-m3

产物 data/eval_v3.json（按 type 与 subtype 两套口径）。
"""

import gc
import io
import json
import math
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch

from . import config
from .embedder import BGE
from .evaluate_v3_bm25 import build_index, search as bm25_search
from .search import Searcher, norm_scores
from .rerank import Reranker

DATA = Path(__file__).resolve().parent.parent / "data"
QFILE = DATA / "corpus" / "eval_queries_v3.jsonl"
IDX = DATA / "index_v2"
OUT = DATA / "eval_v3.json"


def dcg(rels, k):
    return sum((2 ** r - 1) / math.log2(i + 2) for i, r in enumerate(rels[:k]))


def score_one(q, ranking, meta, k=10):
    if q["type"] in ("book", "paper_title"):
        rel = [1 if meta[d]["book"] == q["gold_books"][0] else 0 for d in ranking[:k]]
        recall = 1.0 if any(rel) else 0.0
    else:
        gold = set(q["gold_chunks"])
        rel = [1 if d in gold else 0 for d in ranking[:k]]
        recall = len([r for r in rel if r]) / max(1, min(len(gold), k))
    mrr = 0.0
    for i, r in enumerate(rel):
        if r:
            mrr = 1.0 / (i + 1)
            break
    idcg = dcg(sorted(rel, reverse=True), k)
    return recall, mrr, (dcg(rel, k) / idcg if idcg else 0.0)


def agg(rows, key):
    out = {}
    for g in sorted({r[key] for r in rows}):
        sub = [r for r in rows if r[key] == g]
        out[g] = [round(sum(x["R"] for x in sub) / len(sub), 4),
                  round(sum(x["MRR"] for x in sub) / len(sub), 4),
                  round(sum(x["nDCG"] for x in sub) / len(sub), 4), len(sub)]
    out["avg"] = round(sum(r["R"] for r in rows) / len(rows), 4)
    return out


def fuse(a, b, wa, wb, k=50):
    an, bn = norm_scores(a), norm_scores(b)
    sc = defaultdict(float)
    for i, v in an.items():
        sc[i] += wa * v
    for i, v in bn.items():
        sc[i] += wb * v
    return [x for x in sorted(sc, key=lambda x: -sc[x])][:k]


def main():
    t0 = time.time()
    queries = [json.loads(l) for l in io.open(QFILE, encoding="utf-8")]
    searcher = Searcher(index_dir=str(IDX))
    searcher.dense = None
    meta = searcher.meta

    post, idf, dl, avgdl = build_index(t0)

    emb = BGE(device="cuda")
    dvs, lxs = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)
    del emb
    gc.collect()
    torch.cuda.empty_cache()
    print("[encode] %d queries %.0fs" % (len(queries), time.time() - t0), flush=True)

    raw = []
    for i, (dv, lx) in enumerate(zip(dvs, lxs)):
        d = searcher.dense_search(dv, k=200)
        s = searcher.sparse_search(lx, k=200)
        b = bm25_search(queries[i], post, idf, dl, avgdl, k=200)
        bdict = {x: 1.0 / (j + 1) for j, x in enumerate(b)}
        raw.append({"dense": d, "sparse": s, "bm25": bdict})

    def rank(i, name, k=10):
        r = raw[i]
        if name == "dense":
            return [x for x in sorted(r["dense"], key=lambda x: -r["dense"][x])][:k]
        if name == "sparse":
            return [x for x in sorted(r["sparse"], key=lambda x: -r["sparse"][x])][:k]
        if name == "bm25":
            return [x for x in sorted(r["bm25"], key=lambda x: -r["bm25"][x])][:k]
        if name == "bm25+dense-6:4":
            return fuse(r["bm25"], r["dense"], 0.6, 0.4, k)
        if name == "bm25+dense-4:6":
            return fuse(r["bm25"], r["dense"], 0.4, 0.6, k)
        if name == "rrf(bm25,dense)":
            f = Searcher.rrf([r["bm25"], r["dense"]], [1.0, 1.0])
            return [x for x in sorted(f, key=lambda x: -f[x])][:k]
        if name == "rrf(dense,sparse)":
            f = Searcher.rrf([r["dense"], r["sparse"]], [1.0, 1.0])
            return [x for x in sorted(f, key=lambda x: -f[x])][:k]
        raise KeyError(name)

    CONFIGS = ["dense", "sparse", "bm25", "bm25+dense-6:4", "bm25+dense-4:6",
               "rrf(bm25,dense)", "rrf(dense,sparse)"]

    out = {}
    for name in CONFIGS:
        rows = []
        for i, q in enumerate(queries):
            r, m, n = score_one(q, rank(i, name), meta, 10)
            rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
        out[name] = {"by_type": agg(rows, "type"), "by_subtype": agg(rows, "subtype")}
        print("[%s] by_type=%s" % (name, {k: (v[0] if k != "avg" else v) for k, v in out[name]["by_type"].items()}),
              flush=True)

    # ---- 重排 ----
    wanted = set()
    cand = {}
    for name in ("sparse", "bm25+dense-6:4"):
        lst = [rank(i, name, k=50) for i in range(len(queries))]
        cand[name] = lst
        for x in lst:
            wanted.update(x)
    print("[rerank] unique docs=%d" % len(wanted), flush=True)

    texts = searcher.texts_of(wanted) if hasattr(searcher, "texts_of") else None
    if texts is None:
        import pickle
        allt = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
        texts = {i: allt[i] for i in wanted if 0 <= i < len(allt)}
        del allt

    rr = Reranker(device="cuda", fp16=True)
    for name in ("sparse", "bm25+dense-6:4"):
        rows = []
        for i, q in enumerate(queries):
            ids = cand[name][i]
            docs = [texts.get(x, "") for x in ids]
            sc = rr.score(q["q"], docs, batch_size=16, max_length=448)
            order = [ids[j] for j in np.argsort(-sc)][:10]
            r, m, n = score_one(q, order, meta, 10)
            rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
        key = "rerank(%s)" % name
        out[key] = {"by_type": agg(rows, "type"), "by_subtype": agg(rows, "subtype")}
        print("[%s] by_type=%s" % (key, {k: (v[0] if k != "avg" else v) for k, v in out[key]["by_type"].items()}),
              flush=True)

    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s  总耗时 %.0fs" % (OUT, time.time() - t0))


if __name__ == "__main__":
    main()
