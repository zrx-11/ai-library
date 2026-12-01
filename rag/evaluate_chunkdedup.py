"""块级去重评测：完全重复块 + 随机删同等块数对照。

去重集合 = 完全重复组里除最小 id 外的全部块，且排除评测集 gold_chunks。
对照集合 = 从剩下的块里随机抽同等数量。

四配置：base / chunk_dedup / base_rerank / chunk_dedup_rerank，
外加 ctrl 与 ctrl_rerank 两组。

产物 data/eval_v3_chunkdedup.json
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
OUT = DATA / "eval_v3_chunkdedup.json"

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


def fuse(a, b, wa, wb, k=50, drop_ids=None):
    an, bn = norm_scores(a), norm_scores(b)
    sc = defaultdict(float)
    for i, v in an.items():
        sc[i] += wa * v
    for i, v in bn.items():
        sc[i] += wb * v
    out = []
    for i in sorted(sc, key=lambda x: -sc[x]):
        if drop_ids and i in drop_ids:
            continue
        out.append(i)
        if len(out) >= k:
            break
    return out


def build_drop(meta, texts, gold_all):
    """完全重复组里保留最小 id，其余可删；gold 块强制保留。

    返回 (可删块集合, 所有落在完全重复组里的块)。
    """
    buckets = defaultdict(list)
    for i, m in enumerate(meta):
        if m["book"] in DROPPED_BOOKS:
            continue
        b = body(texts[i], m)
        if len(b) >= MIN_LEN:
            buckets[b].append(i)
    drop = set()
    in_dup = set()
    for b, ids in buckets.items():
        if len(ids) < 2:
            continue
        in_dup.update(ids)
        keep = min(ids)
        for i in ids:
            if i != keep:
                drop.add(i)
    drop -= gold_all
    return drop, in_dup


DROPPED_BOOKS = set()


def main():
    t0 = time.time()
    global DROPPED_BOOKS
    queries = [json.loads(l) for l in io.open(QFILE, encoding="utf-8")]
    keep_map = json.load(io.open(DATA / "book_dedup.json", encoding="utf-8"))["keep_map"]
    DROPPED_BOOKS = set(keep_map.keys())

    searcher = Searcher(index_dir=str(IDX))
    searcher.dense = None
    meta = searcher.meta
    allt = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    gold_all = {g for q in queries for g in q["gold_chunks"]}

    drop, in_dup = build_drop(meta, allt, gold_all)
    print("[chunk_dedup] 可删块 %d，落在重复组内的块共 %d" % (len(drop), len(in_dup)), flush=True)

    # 随机对照：同等数量，排除被删书目、排除任何重复组内的块、排除 gold
    alive = [i for i, m in enumerate(meta)
             if m["book"] not in DROPPED_BOOKS and i not in gold_all and i not in in_dup]
    random.seed(SEED)
    ctrl = set(random.sample(alive, len(drop)))
    print("[ctrl] 随机删 %d 块（候选池 %d）" % (len(ctrl), len(alive)), flush=True)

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

    cand = {}
    for name, ds in (("base", None), ("chunk_dedup", drop), ("ctrl", ctrl)):
        cand[name] = [fuse(raw[i]["bm25"], raw[i]["dense"], 0.6, 0.4, 50, ds)
                      for i in range(len(queries))]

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
    for name in ("base", "chunk_dedup", "ctrl"):
        rows = []
        for i, q in enumerate(queries):
            ids = cand[name][i]
            sc = rr.score(q["q"], [texts.get(x, "") for x in ids], batch_size=16, max_length=448)
            order = [ids[j] for j in np.argsort(-sc)][:10]
            r, m, n = score_one(q, order, meta, 10)
            rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
        key = name + "_rerank"
        out[key] = {"by_type": agg(rows), "by_subtype": agg(rows, "subtype")}
        a = out[key]["by_type"]["avg"]
        print("[%-12s] R=%.4f MRR=%.4f nDCG=%.4f" % (key, a[0], a[1], a[2]), flush=True)

    s = {}
    for k in ("base", "chunk_dedup", "ctrl", "base_rerank", "chunk_dedup_rerank", "ctrl_rerank"):
        a = out[k]["by_type"]["avg"]
        s[k] = {"R": a[0], "MRR": a[1], "nDCG": a[2]}
    s["net_vs_ctrl"] = {m: round(s["chunk_dedup"][m] - s["ctrl"][m], 4) for m in ("R", "MRR", "nDCG")}
    s["net_vs_ctrl_rerank"] = {m: round(s["chunk_dedup_rerank"][m] - s["ctrl_rerank"][m], 4)
                               for m in ("R", "MRR", "nDCG")}
    out["summary"] = s
    print("\n[summary] %s" % json.dumps(s, ensure_ascii=False, indent=1), flush=True)

    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s  总耗时 %.0fs" % (OUT, time.time() - t0))


if __name__ == "__main__":
    main()
