"""E5b：按 MRR 重选融合权重后的重排对照。

E1 的 6:4（w_dense=0.40）是在 R@10 单指标下选出来的，MRR 只有 .3794；
E5 的权重扫描显示 MRR 最优在 w=0.80（.5384）、nDCG 最优也在 0.80（.5673）。
本脚本验证：把重排的候选集换成 dense 主导的融合结果，指标是否随之上升。

对照口径与 E1 完全一致：候选深度 50、重排 max_length 448、batch 16、取前 10 评分。

用法：
    python -m rag.evaluate_rerank_weight 0.70 0.80 union

产物 data/eval_v3_rerank_weight.json
"""

import gc
import io
import json
import math
import pickle
import sys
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
OUT = DATA / "eval_v3_rerank_weight.json"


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
    out["avg"] = [round(sum(r["R"] for r in rows) / len(rows), 4),
                  round(sum(r["MRR"] for r in rows) / len(rows), 4),
                  round(sum(r["nDCG"] for r in rows) / len(rows), 4), len(rows)]
    return out


def fused(dn, bn, w, k=50):
    sc = defaultdict(float)
    for i, v in dn.items():
        sc[i] += w * v
    for i, v in bn.items():
        sc[i] += (1 - w) * v
    return [x for x in sorted(sc, key=lambda x: -sc[x])][:k]


def main():
    t0 = time.time()
    cfgs = sys.argv[1:] or ["0.80"]
    queries = [json.loads(l) for l in io.open(QFILE, encoding="utf-8")]
    searcher = Searcher(index_dir=str(IDX))
    searcher.dense = None
    meta = searcher.meta
    post, idf, dl, avgdl = build_index(t0)

    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)
    del emb
    gc.collect()
    torch.cuda.empty_cache()

    pairs = []
    for i, dv in enumerate(dvs):
        d = searcher.dense_search(dv, k=200)
        b = bm25_search(queries[i], post, idf, dl, avgdl, k=200)
        bdict = {x: 1.0 / (j + 1) for j, x in enumerate(b)}
        pairs.append((norm_scores(d), norm_scores(bdict)))
    print("[recall] %.0fs" % (time.time() - t0), flush=True)

    # 生成每个配置的候选
    cand = {}
    for cfg in cfgs:
        if cfg == "union":
            cand[cfg] = [list(dict.fromkeys(fused(pairs[i][0], pairs[i][1], 0.40, 50)
                                            + fused(pairs[i][0], pairs[i][1], 0.80, 50)))
                         for i in range(len(queries))]
        else:
            w = float(cfg)
            cand[cfg] = [fused(pairs[i][0], pairs[i][1], w, 50) for i in range(len(queries))]
    print("[cand] %s" % {k: round(sum(len(x) for x in v) / len(v), 1) for k, v in cand.items()}, flush=True)

    wanted = set()
    for lst in cand.values():
        for x in lst:
            wanted.update(x)
    allt = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    texts = {i: allt[i] for i in wanted if 0 <= i < len(allt)}
    del allt
    print("[texts] unique=%d %.0fs" % (len(wanted), time.time() - t0), flush=True)

    rr = Reranker(device="cuda", fp16=True)
    out = {}
    for cfg in cfgs:
        rows = []
        for i, q in enumerate(queries):
            ids = cand[cfg][i]
            docs = [texts.get(x, "") for x in ids]
            sc = rr.score(q["q"], docs, batch_size=16, max_length=448)
            order = [ids[j] for j in np.argsort(-sc)][:10]
            r, m, n = score_one(q, order, meta, 10)
            rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
        out[cfg] = {"by_type": agg(rows, "type"), "by_subtype": agg(rows, "subtype")}
        a = out[cfg]["by_type"]["avg"]
        print("[rerank w=%s] R=%.4f MRR=%.4f nDCG=%.4f  (%.0fs)"
              % (cfg, a[0], a[1], a[2], time.time() - t0), flush=True)

    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s  总耗时 %.0fs" % (OUT, time.time() - t0))


if __name__ == "__main__":
    main()
