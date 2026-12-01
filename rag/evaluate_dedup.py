"""书目去重后的检索对照。

去重方式：不重建索引，在候选生成阶段剔除被合并书目的块，
保持块 id 与评测集不变，只用 book_dedup.json 里的 keep_map 做过滤。

四个配置：
    base        —— 原管线（bm25+dense 6:4 融合 top50 → top10）
    dedup       —— 同上，但融合时跳过重复书
    base_rerank —— 原管线 + 重排
    dedup_rerank—— 去重 + 重排

产物 data/eval_v3_dedup.json
"""

import gc
import io
import json
import math
import pickle
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch

from .embedder import BGE
from .evaluate_v3_bm25 import build_index, search as bm25_search
from .search import Searcher, norm_scores
from .rerank import Reranker

DATA = Path(__file__).resolve().parent.parent / "data"
QFILE = DATA / "corpus" / "eval_queries_v3.jsonl"
IDX = DATA / "index_v2"
DEDUP = DATA / "book_dedup.json"
OUT = DATA / "eval_v3_dedup.json"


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


def fuse(a, b, wa, wb, k=50, drop_books=None, meta=None):
    an, bn = norm_scores(a), norm_scores(b)
    sc = defaultdict(float)
    for i, v in an.items():
        sc[i] += wa * v
    for i, v in bn.items():
        sc[i] += wb * v
    out = []
    for i in sorted(sc, key=lambda x: -sc[x]):
        if drop_books and meta[i]["book"] in drop_books:
            continue
        out.append(i)
        if len(out) >= k:
            break
    return out


def main():
    t0 = time.time()
    queries = [json.loads(l) for l in io.open(QFILE, encoding="utf-8")]
    searcher = Searcher(index_dir=str(IDX))
    searcher.dense = None
    meta = searcher.meta
    post, idf, dl, avgdl = build_index(t0)
    drop = set(json.load(io.open(DEDUP, encoding="utf-8"))["keep_map"].keys())
    print("[dedup] 剔除书目 %d 本" % len(drop), flush=True)

    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)
    del emb
    gc.collect()
    torch.cuda.empty_cache()

    raw = []
    for i, dv in enumerate(dvs):
        d = searcher.dense_search(dv, k=200)
        b = bm25_search(queries[i], post, idf, dl, avgdl, k=200)
        bdict = {x: 1.0 / (j + 1) for j, x in enumerate(b)}
        raw.append({"dense": d, "bm25": bdict})
    print("[recall] %.0fs" % (time.time() - t0), flush=True)

    cand = {
        "base": [fuse(raw[i]["bm25"], raw[i]["dense"], 0.6, 0.4, 50) for i in range(len(queries))],
        "dedup": [fuse(raw[i]["bm25"], raw[i]["dense"], 0.6, 0.4, 50, drop, meta)
                  for i in range(len(queries))],
    }
    print("[cand] base=%.1f dedup=%.1f"
          % (sum(len(x) for x in cand["base"]) / len(queries),
             sum(len(x) for x in cand["dedup"]) / len(queries)), flush=True)

    out = {}
    for name in ("base", "dedup"):
        rows = []
        for i, q in enumerate(queries):
            r, m, n = score_one(q, cand[name][i][:10], meta, 10)
            rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
        out[name] = {"by_type": agg(rows, "type"), "by_subtype": agg(rows, "subtype")}
        a = out[name]["by_type"]["avg"]
        print("[%s] R=%.4f MRR=%.4f nDCG=%.4f" % (name, a[0], a[1], a[2]), flush=True)

    # 重排
    wanted = set()
    for name in cand:
        for x in cand[name]:
            wanted.update(x)
    allt = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    texts = {i: allt[i] for i in wanted if 0 <= i < len(allt)}
    del allt
    rr = Reranker(device="cuda", fp16=True)

    for name in ("base", "dedup"):
        rows = []
        for i, q in enumerate(queries):
            ids = cand[name][i]
            sc = rr.score(q["q"], [texts.get(x, "") for x in ids], batch_size=16, max_length=448)
            order = [ids[j] for j in np.argsort(-sc)][:10]
            r, m, n = score_one(q, order, meta, 10)
            rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
        key = name + "_rerank"
        out[key] = {"by_type": agg(rows, "type"), "by_subtype": agg(rows, "subtype")}
        a = out[key]["by_type"]["avg"]
        print("[%s] R=%.4f MRR=%.4f nDCG=%.4f" % (key, a[0], a[1], a[2]), flush=True)

    # 汇总裁
    summary = {}
    for k in ("base", "dedup", "base_rerank", "dedup_rerank"):
        if k in out:
            a = out[k]["by_type"]["avg"]
            summary[k] = {"R": a[0], "MRR": a[1], "nDCG": a[2]}
    summary["delta_dedup"] = {m: round(summary["dedup"][m] - summary["base"][m], 4)
                              for m in ("R", "MRR", "nDCG")}
    if "dedup_rerank" in summary:
        summary["delta_dedup_rerank"] = {m: round(summary["dedup_rerank"][m] - summary["base_rerank"][m], 4)
                                         for m in ("R", "MRR", "nDCG")}
    out["summary"] = summary
    print("\n[summary] %s" % json.dumps(summary, ensure_ascii=False, indent=1), flush=True)

    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s  总耗时 %.0fs" % (OUT, time.time() - t0))


if __name__ == "__main__":
    main()
