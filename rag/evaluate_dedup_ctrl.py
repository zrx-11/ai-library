"""去重效应 vs 语料收缩效应的对照实验。

对照组：从不重复的书里随机抽 84 本剔除，总块数尽量贴合去重组删掉的 32,715 块。
如果随机剔除同样规模的块也能涨，说明增益来自"候选池变稀"而非"去重"。

产物 data/eval_v3_dedup_ctrl.json
"""

import gc
import io
import json
import math
import pickle
import random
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
OUT = DATA / "eval_v3_dedup_ctrl.json"

SEED = 42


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


def agg(rows, key="type"):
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


def build_ctrl(meta, keep_map):
    """随机抽 84 本不重复的书，总块数贴合 32715。"""
    sizes = defaultdict(int)
    for m in meta:
        if m["type"] == "book":
            sizes[m["book"]] += 1
    pool = [b for b in sizes if b not in keep_map]
    random.seed(SEED)
    random.shuffle(pool)
    chosen, total = [], 0
    for b in pool:
        if total >= 32715:
            break
        chosen.append(b)
        total += sizes[b]
    print("[ctrl] 随机抽 %d 本，共 %d 块（去重组为 84 本 32715 块）"
          % (len(chosen), total), flush=True)
    return set(chosen)


def main():
    t0 = time.time()
    queries = [json.loads(l) for l in io.open(QFILE, encoding="utf-8")]
    searcher = Searcher(index_dir=str(IDX))
    searcher.dense = None
    meta = searcher.meta
    post, idf, dl, avgdl = build_index(t0)
    drop = build_ctrl(meta, json.load(io.open(DEDUP, encoding="utf-8"))["keep_map"])

    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)
    del emb
    gc.collect()
    torch.cuda.empty_cache()

    cand = []
    for i, dv in enumerate(dvs):
        d = searcher.dense_search(dv, k=200)
        b = bm25_search(queries[i], post, idf, dl, avgdl, k=200)
        bdict = {x: 1.0 / (j + 1) for j, x in enumerate(b)}
        cand.append(fuse(bdict, d, 0.6, 0.4, 50, drop, meta))
    print("[recall] %.0fs" % (time.time() - t0), flush=True)

    rows = []
    for i, q in enumerate(queries):
        r, m, n = score_one(q, cand[i][:10], meta, 10)
        rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
    out = {"ctrl": {"by_type": agg(rows), "by_subtype": agg(rows, "subtype")}}
    a = out["ctrl"]["by_type"]["avg"]
    print("[ctrl] R=%.4f MRR=%.4f nDCG=%.4f" % (a[0], a[1], a[2]), flush=True)

    wanted = set()
    for x in cand:
        wanted.update(x)
    allt = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    texts = {i: allt[i] for i in wanted if 0 <= i < len(allt)}
    del allt
    rr = Reranker(device="cuda", fp16=True)
    rows = []
    for i, q in enumerate(queries):
        ids = cand[i]
        sc = rr.score(q["q"], [texts.get(x, "") for x in ids], batch_size=16, max_length=448)
        order = [ids[j] for j in np.argsort(-sc)][:10]
        r, m, n = score_one(q, order, meta, 10)
        rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
    out["ctrl_rerank"] = {"by_type": agg(rows), "by_subtype": agg(rows, "subtype")}
    a = out["ctrl_rerank"]["by_type"]["avg"]
    print("[ctrl_rerank] R=%.4f MRR=%.4f nDCG=%.4f" % (a[0], a[1], a[2]), flush=True)

    # 与去重组对照
    ded = json.load(io.open(DATA / "eval_v3_dedup.json", encoding="utf-8"))
    print("\n%-14s %-24s %-24s %-24s" % ("配置", "R", "MRR", "nDCG"))
    for name, src in (("base", ded["base"]["by_type"]["avg"]),
                      ("ctrl(随机删84本)", out["ctrl"]["by_type"]["avg"]),
                      ("dedup(真去重)", ded["dedup"]["by_type"]["avg"]),
                      ("base_rerank", ded["base_rerank"]["by_type"]["avg"]),
                      ("ctrl_rerank", out["ctrl_rerank"]["by_type"]["avg"]),
                      ("dedup_rerank", ded["dedup_rerank"]["by_type"]["avg"])):
        print("%-14s %.4f%-14s %.4f%-14s %.4f" % (name, src[0], "", src[1], "", src[2]))
    print("\n[对照结论] ctrl - base = %s" % [round(out["ctrl"]["by_type"]["avg"][i]
                                                     - ded["base"]["by_type"]["avg"][i], 4)
                                                 for i in range(3)])
    print("[对照结论] dedup - ctrl = %s" % [round(ded["dedup"]["by_type"]["avg"][i]
                                                     - out["ctrl"]["by_type"]["avg"][i], 4)
                                                 for i in range(3)])

    out["compare"] = {"base": ded["base"]["by_type"]["avg"]}
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s  总耗时 %.0fs" % (OUT, time.time() - t0))


if __name__ == "__main__":
    main()
