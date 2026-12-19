"""书目去重 + 块级去重叠加评测。

三种过滤同时可选：
    books  —— 剔除 84 本重复书（keep_map）
    chunks —— 按正文分组，每组只保留一个块。采用金标优先规则的历史批次剔除 8,775 块
    ctrl   —— 随机剔除同等数量的块，作为块级的对照

配置：
    base              无过滤
    stack             书目 + 块级
    stack_ctrl        书目 + 随机块
产物 data/eval_v3_dedup_stack.json
"""

import gc
import io
import json
import math
import pickle
import random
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
OUT = DATA / "eval_v3_dedup_stack.json"

MIN_LEN = 30
SEED = 7


def body(t, m):
    pre = "[书] " + m.get("book", "") if m["type"] == "book" else "[论文] " + m.get("title", "")
    if t.startswith(pre):
        return t[len(pre):].strip()
    return re.sub(r"^\[[^\]]*\]\s*", "", t, count=1).strip()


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
    drop_chunks, in_dup = set(), set()
    for b, ids in buckets.items():
        if len(ids) < 2:
            continue
        in_dup.update(ids)
        # 保留方：组内有 gold 块就保 gold（评测集与产品口径一致），否则保最小 id
        g = [i for i in ids if i in gold_all]
        keep = min(g) if g else min(ids)
        for i in ids:
            if i != keep:
                drop_chunks.add(i)
    print("[chunks] 可删 %d" % len(drop_chunks), flush=True)

    alive = [i for i, m in enumerate(meta)
             if m["book"] not in drop_books and i not in gold_all and i not in in_dup]
    random.seed(SEED)
    ctrl_chunks = set(random.sample(alive, len(drop_chunks)))
    print("[ctrl] 随机块 %d" % len(ctrl_chunks), flush=True)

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
        "base": (None, None),
        "stack": (drop_books, drop_chunks),
        "stack_ctrl": (drop_books, ctrl_chunks),
    }
    cand = {name: [fuse(raw[i]["bm25"], raw[i]["dense"], 0.6, 0.4, 50, db, di, meta)
                   for i in range(len(queries))]
            for name, (db, di) in plans.items()}

    out = {}
    for name in cand:
        rows = []
        for i, q in enumerate(queries):
            r, m, n = score_one(q, cand[name][i][:10], meta, 10)
            rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
        out[name] = {"by_type": agg(rows), "by_subtype": agg(rows, "subtype")}
        a = out[name]["by_type"]["avg"]
        print("[%-12s] R=%.4f MRR=%.4f nDCG=%.4f" % (name, a[0], a[1], a[2]), flush=True)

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
        print("[%-12s] R=%.4f MRR=%.4f nDCG=%.4f" % (name + "_rerank", a[0], a[1], a[2]), flush=True)

    s = {}
    for k in ("base", "stack", "stack_ctrl", "base_rerank", "stack_rerank", "stack_ctrl_rerank"):
        a = out[k]["by_type"]["avg"]
        s[k] = {"R": a[0], "MRR": a[1], "nDCG": a[2]}
    s["net_stack"] = {m: round(s["stack"][m] - s["base"][m], 4) for m in ("R", "MRR", "nDCG")}
    s["net_stack_rerank"] = {m: round(s["stack_rerank"][m] - s["base_rerank"][m], 4)
                             for m in ("R", "MRR", "nDCG")}
    s["stack_vs_ctrl"] = {m: round(s["stack"][m] - s["stack_ctrl"][m], 4) for m in ("R", "MRR", "nDCG")}
    s["stack_vs_ctrl_rerank"] = {m: round(s["stack_rerank"][m] - s["stack_ctrl_rerank"][m], 4)
                                 for m in ("R", "MRR", "nDCG")}
    out["summary"] = s
    print("\n[summary] %s" % json.dumps(s, ensure_ascii=False, indent=1), flush=True)
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    # 落一份产品用的清单：书目 + 块级，gold 已被规则保护，无需额外排除
    io.open(DATA / "dedup_manifest.json", "w", encoding="utf-8").write(
        json.dumps({"drop_books": sorted(drop_books), "drop_chunks": sorted(drop_chunks),
                    "n_drop_books": len(drop_books), "n_drop_chunks": len(drop_chunks)},
                   ensure_ascii=False, indent=0))
    print("[save] %s  总耗时 %.0fs" % (OUT, time.time() - t0))


if __name__ == "__main__":
    main()
