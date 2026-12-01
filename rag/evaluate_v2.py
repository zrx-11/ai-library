"""v2 索引评测：书 3 类 + 论文 2 类。"""
import json
import math
from pathlib import Path

import numpy as np

from . import config
from .embedder import BGE
from .search import Searcher

DATA = Path(__file__).resolve().parent.parent / "data"
QFILE = DATA / "corpus" / "eval_queries_v2.jsonl"
IDX = DATA / "index_v2"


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
    ndcg = dcg(rel, k) / idcg if idcg else 0.0
    return recall, mrr, ndcg


def run(searcher, queries, qvecs, qlexs, mode="rrf", weights=(1, 1), k=10):
    res = {t: [] for t in ("book", "chapter", "content", "paper_title", "paper_topic")}
    for q, dv, lx in zip(queries, qvecs, qlexs):
        ranking = list(searcher.search(dv, lx, k=k, mode=mode, weights=weights).keys())
        r, m, n = score_one(q, ranking, searcher.meta, k)
        res[q["type"]].append((r, m, n))
    out = {}
    for t, rows in res.items():
        if rows:
            out[t] = tuple(np.mean(rows, axis=0))
    return out


def main():
    queries = [json.loads(l) for l in open(QFILE, encoding="utf-8")]
    searcher = Searcher(index_dir=str(IDX))
    emb = BGE(device="cuda")
    dvs, lxs = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)

    runs = {
        "dense": dict(mode="dense"),
        "sparse": dict(mode="sparse"),
        "rrf-1:1": dict(mode="rrf", weights=(1, 1)),
        "rrf-1:2": dict(mode="rrf", weights=(1, 2)),
        "rrf-2:1": dict(mode="rrf", weights=(2, 1)),
    }
    print(f"{'method':10s} {'type':12s} {'R@10':>6s} {'MRR':>6s} {'nDCG':>6s}")
    for name, kw in runs.items():
        out = run(searcher, queries, list(dvs), lxs, **kw)
        for t, (r, m, n) in out.items():
            print(f"{name:10s} {t:12s} {r:6.3f} {m:6.3f} {n:6.3f}")
        avg = np.mean([v[0] for v in out.values()])
        print(f"{name:10s} {'avg':12s} {avg:6.3f}")


if __name__ == "__main__":
    main()
