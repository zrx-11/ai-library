"""块级去重按来源分类的贡献拆解。

三类：
    inner   —— 同一本书内部（页眉版权水印、目录页与正文重复）
    series  —— 同一本书的多个语言/版本分支（hello-algo 11 个）
    cross   —— 多本不同的书之间（合集与单册、论文与评述）

配置（都建立在书目去重之上）：
    books     —— 只做书目去重（本组基线）
    +inner / +series / +cross —— 分别叠加一类
    +all      —— 三类全上（与 E9 的 stack 一致，用于校验口径）

产物 data/eval_v3_dedup_category.json
"""

import gc
import io
import json
import math
import pickle
import re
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
OUT = DATA / "eval_v3_dedup_category.json"

MIN_LEN = 30
SERIES_PREFIX = ("hello-algo",)


def body(t, m):
    pre = "[书] " + m.get("book", "") if m["type"] == "book" else "[论文] " + m.get("title", "")
    if t.startswith(pre):
        return t[len(pre):].strip()
    return re.sub(r"^\[[^\]]*\]\s*", "", t, count=1).strip()


def is_series(name):
    return any(name.startswith(p) for p in SERIES_PREFIX)


def classify(books):
    books = {b for b in books if b}
    if not books:
        return "paper"
    if len(books) == 1:
        return "inner"
    if all(is_series(b) for b in books):
        return "series"
    return "cross"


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


def fuse(a, b, wa, wb, k=50, drop_books=None, drop_ids=None, meta=None):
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
        if drop_ids and i in drop_ids:
            continue
        out.append(i)
        if len(out) >= k:
            break
    return out


def main():
    t0 = time.time()
    queries = [json.loads(l) for l in io.open(QFILE, encoding="utf-8")]
    keep_map = json.load(io.open(DATA / "book_dedup.json", encoding="utf-8"))["keep_map"]
    drop_books = set(keep_map.keys())

    searcher = Searcher(index_dir=str(IDX))
    searcher.dense = None
    meta = searcher.meta
    allt = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    gold_all = {g for q in queries for g in q["gold_chunks"]}

    buckets = defaultdict(list)
    for i, m in enumerate(meta):
        if m["book"] in drop_books:
            continue
        b = body(allt[i], m)
        if len(b) >= MIN_LEN:
            buckets[b].append(i)

    by_cat = defaultdict(set)
    for b, ids in buckets.items():
        if len(ids) < 2:
            continue
        cat = classify({meta[i]["book"] for i in ids})
        g = [i for i in ids if i in gold_all]
        keep = min(g) if g else min(ids)
        for i in ids:
            if i != keep:
                by_cat[cat].add(i)
    for k in ("inner", "series", "cross", "paper"):
        print("[cat] %-7s 可删 %d" % (k, len(by_cat[k])), flush=True)

    post, idf, dl, avgdl = build_index(t0)
    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)
    del emb
    gc.collect()
    torch.cuda.empty_cache()

    raw = []
    for i, dv in enumerate(dvs):
        d = searcher.dense_search(dv, k=200)
        b = bm25_search(queries[i], post, idf, dl, avgdl, k=200)
        raw.append({"dense": d, "bm25": {x: 1.0 / (j + 1) for j, x in enumerate(b)}})
    print("[recall] %.0fs" % (time.time() - t0), flush=True)

    plans = {
        "books": set(),
        "books_inner": by_cat["inner"],
        "books_series": by_cat["series"],
        "books_cross": by_cat["cross"],
        "books_all": by_cat["inner"] | by_cat["series"] | by_cat["cross"] | by_cat["paper"],
    }
    cand = {name: [fuse(raw[i]["bm25"], raw[i]["dense"], 0.6, 0.4, 50, drop_books, ds, meta)
                   for i in range(len(queries))]
            for name, ds in plans.items()}

    out = {}
    for name in cand:
        rows = []
        for i, q in enumerate(queries):
            r, m, n = score_one(q, cand[name][i][:10], meta, 10)
            rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
        out[name] = {"by_type": agg(rows), "by_subtype": agg(rows, "subtype")}
        a = out[name]["by_type"]["avg"]
        print("[%-13s] R=%.4f MRR=%.4f nDCG=%.4f" % (name, a[0], a[1], a[2]), flush=True)

    wanted = set()
    for v in cand.values():
        for x in v:
            wanted.update(x)
    texts = {i: allt[i] for i in wanted if 0 <= i < len(allt)}
    del allt
    rr = Reranker(device="cuda", fp16=True)
    for name in cand:
        rows = []
        for i, q in enumerate(queries):
            ids = cand[name][i]
            sc = rr.score(q["q"], [texts.get(x, "") for x in ids], batch_size=16, max_length=448)
            order = [ids[j] for j in np.argsort(-sc)][:10]
            r, m, n = score_one(q, order, meta, 10)
            rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
        out[name + "_rerank"] = {"by_type": agg(rows), "by_subtype": agg(rows, "subtype")}
        a = out[name + "_rerank"]["by_type"]["avg"]
        print("[%-13s] R=%.4f MRR=%.4f nDCG=%.4f" % (name + "_rerank", a[0], a[1], a[2]), flush=True)

    base = out["books_rerank"]["by_type"]["avg"]
    s = {"books": {"R": base[0], "MRR": base[1], "nDCG": base[2]}}
    for name in ("books_inner", "books_series", "books_cross", "books_all"):
        a = out[name + "_rerank"]["by_type"]["avg"]
        s[name] = {"R": a[0], "MRR": a[1], "nDCG": a[2],
                   "delta": [round(a[i] - base[i], 4) for i in range(3)]}
    out["summary"] = s
    print("\n[summary]")
    for k, v in s.items():
        if "delta" in v:
            print("  %-13s %.4f/%.4f/%.4f  delta %s" % (k, v["R"], v["MRR"], v["nDCG"], v["delta"]))
        else:
            print("  %-13s %.4f/%.4f/%.4f" % (k, v["R"], v["MRR"], v["nDCG"]))
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s  总耗时 %.0fs" % (OUT, time.time() - t0))


if __name__ == "__main__":
    main()
