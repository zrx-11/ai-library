"""评测：三类 query 上的 Recall / MRR / nDCG。"""
import json
import math

import numpy as np

from . import config
from .embedder import BGE
from .search import Searcher


def load_queries():
    return [json.loads(l) for l in open(config.CORPUS / "eval_queries.jsonl", encoding="utf-8")]


def dcg(rels, k):
    return sum((2 ** r - 1) / math.log2(i + 2) for i, r in enumerate(rels[:k]))


def score_one(q, ranking, searcher, k=10):
    meta = searcher.meta
    if q["type"] == "book":
        rel = [1 if meta[d]["book"] == q["gold_books"][0] else 0 for d in ranking[:k]]
        recall = 1.0 if any(rel) else 0.0
    elif q["type"] == "chapter":
        gold = set(q["gold_chunks"])
        rel = [1 if d in gold else 0 for d in ranking[:k]]
        recall = len([r for r in rel if r]) / max(1, min(len(gold), k))
    else:
        gold = set(q["gold_chunks"])
        rel = [1 if d in gold else 0 for d in ranking[:k]]
        recall = len([r for r in rel if r]) / max(1, len(gold))

    mrr = 0.0
    for i, r in enumerate(rel):
        if r:
            mrr = 1.0 / (i + 1)
            break
    idcg = dcg(sorted(rel, reverse=True), k)
    ndcg = dcg(rel, k) / idcg if idcg else 0.0
    return recall, mrr, ndcg


def run(name, searcher, queries, qvecs, qlexs, mode="rrf", weights=(1, 1), k=10):
    res = {"book": [], "chapter": [], "content": []}
    for q, dv, lx in zip(queries, qvecs, qlexs):
        ranking = list(searcher.search(dv, lx, k=k, mode=mode, weights=weights).keys())
        r, m, n = score_one(q, ranking, searcher, k)
        res[q["type"]].append((r, m, n))
    out = {}
    for t, rows in res.items():
        if rows:
            out[t] = tuple(np.mean(rows, axis=0))
    return out


def main():
    searcher = Searcher()
    queries = load_queries()
    emb = BGE(device="cuda")
    texts = [q["q"] for q in queries]
    dvs, lxs = emb.encode(texts, batch_size=16, max_length=128)
    qvecs = list(dvs)
    qlexs = lxs

    runs = {
        "dense": dict(mode="dense"),
        "sparse": dict(mode="sparse"),
        "rrf-1:1": dict(mode="rrf", weights=(1, 1)),
        "rrf-1:2": dict(mode="rrf", weights=(1, 2)),
        "rrf-2:1": dict(mode="rrf", weights=(2, 1)),
    }
    print(f"{'method':12s} {'type':8s} {'R@10':>6s} {'MRR':>6s} {'nDCG':>6s}")
    for name, kw in runs.items():
        out = run(name, searcher, queries, qvecs, qlexs, **kw)
        for t, (r, m, n) in out.items():
            print(f"{name:12s} {t:8s} {r:6.3f} {m:6.3f} {n:6.3f}")
        r = np.mean([v[0] for v in out.values()])
        print(f"{name:12s} {'avg':8s} {r:6.3f}")


if __name__ == "__main__":
    main()
