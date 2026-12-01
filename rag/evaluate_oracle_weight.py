"""E5-oracle：融合权重的自适应上界实验。

只做后处理，不改检索代码。复用 E1 的口径：
    对 90 条 query 各取 dense / bm25 top200，min-max 归一后按 w_dense 加权融合 top50，取 top10 算指标。

同时算 R@10 / MRR / nDCG 三套指标：
    R@10 离散值少（0/0.33/0.5/1.0），argmax 会在平局时误判最优权重；
    MRR 与 nDCG 连续，适合判断权重是否真的影响排序。

四组数字，按可实现性从低到高：
    grid     —— 17 个固定 w 的全局平均（对照 E1 的 6:4 = .514）
    loo      —— 留一法：用其余 89 条选 w 再评第 90 条（无过拟合下界）
    subtype  —— 每个 subtype 各配一个 w（3 参数，实践中可用分类器实现）
    oracle   —— 每条 query 各挑最优 w（90 参数，纯上界，仅作参照）

另输出权重敏感性诊断：有多少条 query 的指标会随 w 变化。

产物 data/eval_v3_oracle.json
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

DATA = Path(__file__).resolve().parent.parent / "data"
QFILE = DATA / "corpus" / "eval_queries_v3.jsonl"
IDX = DATA / "index_v2"
OUT = DATA / "eval_v3_oracle.json"

WEIGHTS = [round(0.10 + 0.05 * i, 2) for i in range(17)]  # 0.10 .. 0.90
METRICS = ("R", "MRR", "nDCG")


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


def fused(dn, bn, w, k=50):
    sc = defaultdict(float)
    for i, v in dn.items():
        sc[i] += w * v
    for i, v in bn.items():
        sc[i] += (1 - w) * v
    return [x for x in sorted(sc, key=lambda x: -sc[x])][:k]


def main():
    t0 = time.time()
    queries = [json.loads(l) for l in io.open(QFILE, encoding="utf-8")]
    n = len(queries)
    searcher = Searcher(index_dir=str(IDX))
    searcher.dense = None
    meta = searcher.meta
    post, idf, dl, avgdl = build_index(t0)

    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)
    del emb
    gc.collect()
    torch.cuda.empty_cache()
    print("[encode] %.0fs" % (time.time() - t0), flush=True)

    pairs = []
    for i, dv in enumerate(dvs):
        d = searcher.dense_search(dv, k=200)
        b = bm25_search(queries[i], post, idf, dl, avgdl, k=200)
        bdict = {x: 1.0 / (j + 1) for j, x in enumerate(b)}
        pairs.append((norm_scores(d), norm_scores(bdict)))
    print("[recall] %.0fs" % (time.time() - t0), flush=True)

    # 三套指标各一个 n x 17 矩阵
    M = {k: np.zeros((n, len(WEIGHTS))) for k in METRICS}
    for i, (dn, bn) in enumerate(pairs):
        for wi, w in enumerate(WEIGHTS):
            r, m, nd = score_one(queries[i], fused(dn, bn, w), meta, 10)
            M["R"][i, wi], M["MRR"][i, wi], M["nDCG"][i, wi] = r, m, nd
    print("[score] %.0fs" % (time.time() - t0), flush=True)

    subs = sorted({q["subtype"] for q in queries})
    types = sorted({q["type"] for q in queries})

    def avg_curve(mat, idx):
        return [round(float(mat[idx, wi].mean()), 4) for wi in range(len(WEIGHTS))]

    out = {"weights": WEIGHTS, "metrics": {}}

    for mt in METRICS:
        mat = M[mt]
        gavg = mat.mean(axis=0)
        gbest = int(gavg.argmax())
        # 留一法
        loo = []
        for i in range(n):
            mask = np.ones(n, bool)
            mask[i] = False
            wbest = int(mat[mask].mean(axis=0).argmax())
            loo.append(float(mat[i, wbest]))
        # subtype 策略
        sub_choice = {}
        for s in subs:
            idx = [i for i, q in enumerate(queries) if q["subtype"] == s]
            sub_choice[s] = int(mat[idx].mean(axis=0).argmax())
        st = [float(mat[i, sub_choice[q["subtype"]]]) for i, q in enumerate(queries)]
        # type 策略
        typ_choice = {}
        for tp in types:
            idx = [i for i, q in enumerate(queries) if q["type"] == tp]
            typ_choice[tp] = int(mat[idx].mean(axis=0).argmax())
        # 逐条 oracle
        orc = mat.max(axis=1)
        # 敏感性：极差 > 1e-9 的 query 数
        span = mat.max(axis=1) - mat.min(axis=1)
        nsens = int((span > 1e-9).sum())
        orc_sens = float(mat[span > 1e-9].max(axis=1).mean()) if nsens else float("nan")

        out["metrics"][mt] = {
            "grid": {("%.2f" % w): round(float(gavg[wi]), 4) for wi, w in enumerate(WEIGHTS)},
            "global_best": {"w": WEIGHTS[gbest], "avg": round(float(gavg[gbest]), 4)},
            "loo": {"avg": round(float(np.mean(loo)), 4),
                    "gain": round(float(np.mean(loo)) - float(gavg[gbest]), 4)},
            "subtype_policy": {"w": {s: WEIGHTS[c] for s, c in sub_choice.items()},
                               "avg": round(float(np.mean(st)), 4),
                               "gain": round(float(np.mean(st)) - float(gavg[gbest]), 4)},
            "type_policy": {"w": {tp: WEIGHTS[c] for tp, c in typ_choice.items()},
                            "avg": round(float(np.mean([mat[i, typ_choice[q["type"]]]
                                                        for i, q in enumerate(queries)])), 4)},
            "oracle": {"avg": round(float(orc.mean()), 4),
                       "gain": round(float(orc.mean()) - float(gavg[gbest]), 4),
                       "n_sensitive": nsens,
                       "avg_on_sensitive": round(orc_sens, 4) if nsens else None},
            "curves": {
                "by_subtype": {s: avg_curve(mat, [i for i, q in enumerate(queries) if q["subtype"] == s])
                               for s in subs},
                "by_type": {tp: avg_curve(mat, [i for i, q in enumerate(queries) if q["type"] == tp])
                            for tp in types},
            },
        }
        print("[%s] global w=%.2f %.4f | loo %.4f (%+.4f) | subtype %.4f (%+.4f) | oracle %.4f (%+.4f, sens %d)"
              % (mt, WEIGHTS[gbest], gavg[gbest],
                 np.mean(loo), np.mean(loo) - gavg[gbest],
                 np.mean(st), np.mean(st) - gavg[gbest],
                 orc.mean(), orc.mean() - gavg[gbest], nsens), flush=True)

    # 逐条明细（以 MRR 为准，连续指标）
    detail = []
    for i, q in enumerate(queries):
        detail.append({
            "i": i, "type": q["type"], "subtype": q["subtype"],
            "R_global": round(float(M["R"][i, int(M["R"].mean(axis=0).argmax())]), 4),
            "R_oracle": round(float(M["R"][i].max()), 4),
            "MRR_global": round(float(M["MRR"][i, int(M["MRR"].mean(axis=0).argmax())]), 4),
            "MRR_oracle": round(float(M["MRR"][i].max()), 4),
            "best_w_mrr": WEIGHTS[int(M["MRR"][i].argmax())],
        })
    out["detail"] = detail

    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s  总耗时 %.0fs" % (OUT, time.time() - t0))


if __name__ == "__main__":
    main()
