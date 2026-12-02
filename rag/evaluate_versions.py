"""E11 版本组折叠评测。

在 stack（书目去重 + 块级去重）之上，把同一版本组的多个成员折叠成一条。
折叠发生在重排之后：重排给出 50 条顺序，同组只留第一条，再取前 10。

产物 data/eval_v3_versions.json
"""
import gc
import io
import json
import time

import numpy as np
import torch

from .embedder import BGE
from .evaluate_v3_bm25 import build_index, search as bm25_search
from .evaluate_dedup_stack import score_one, agg, fuse, MIN_LEN, QFILE, IDX, DATA
from .search import Searcher
from .rerank import Reranker

OUT = DATA / "eval_v3_versions.json"


def collapse(ids, version_of, meta, k=10):
    seen, out = set(), []
    for i in ids:
        g = version_of.get(meta[i]["book"])
        key = ("g", g) if g is not None else ("d", i)
        if key in seen:
            continue
        seen.add(key)
        out.append(i)
        if len(out) >= k:
            break
    return out


def limit(ids, mode, per, version_of, meta, k=10):
    """限制每个 book（或每个版本组）在结果里出现几次。

    mode="book"  同书最多 per 条；
    mode="group" 同版本组最多 per 条，跨语言版本也共享配额。
    """
    seen, out = {}, []
    for i in ids:
        b = meta[i]["book"]
        key = version_of.get(b, b) if mode == "group" else b
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > per:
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
    vers = json.load(io.open(DATA / "book_versions.json", encoding="utf-8"))
    version_of = {}
    rep_of = {}
    for g in vers["groups"]:
        for m in g["members"]:
            version_of[m] = g["group"]
        rep_of[g["group"]] = g["rep"]
    print("[versions] groups=%d members=%d" % (len(vers["groups"]), len(version_of)), flush=True)

    searcher = Searcher(index_dir=str(IDX))
    searcher.dense = None
    meta = searcher.meta
    import pickle
    allt = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    gold_all = {g for q in queries for g in q["gold_chunks"]}

    buckets = {}
    for i, m in enumerate(meta):
        if m["book"] in drop_books:
            continue
        b = re_body(allt[i], m)
        if len(b) >= MIN_LEN:
            buckets.setdefault(b, []).append(i)
    drop_chunks, in_dup = set(), set()
    for ids in buckets.values():
        if len(ids) < 2:
            continue
        in_dup.update(ids)
        g = [i for i in ids if i in gold_all]
        keep = min(g) if g else min(ids)
        drop_chunks.update(i for i in ids if i != keep)

    post, idf, dl, avgdl = build_index(t0)
    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)
    del emb
    gc.collect()
    torch.cuda.empty_cache()

    fused_all = []
    for i, dv in enumerate(dvs):
        d = searcher.dense_search(dv, k=200)
        b = bm25_search(queries[i], post, idf, dl, avgdl, k=200)
        fused_all.append(fuse({x: 1.0 / (j + 1) for j, x in enumerate(b)}, d, 0.6, 0.4, 50,
                              drop_books, drop_chunks, meta))
    print("[recall] %.0fs" % (time.time() - t0), flush=True)

    wanted = set()
    for v in fused_all:
        wanted.update(v)
    texts = {i: allt[i] for i in wanted if 0 <= i < len(allt)}
    del allt
    rr = Reranker(device="cuda", fp16=True)

    # 重排只做一次并缓存：后续调参不必再跑 GPU。
    cache = DATA / "_order_cache.json"
    if cache.exists():
        base_order = json.load(io.open(cache, encoding="utf-8"))
        print("[cache] %d orders" % len(base_order), flush=True)
    else:
        base_order = []
        for i, q in enumerate(queries):
            ids = fused_all[i]
            sc = rr.score(q["q"], [texts.get(x, "") for x in ids], batch_size=16, max_length=448)
            base_order.append([ids[j] for j in np.argsort(-sc)])
            if (i + 1) % 10 == 0:
                print("  rerank %d/%d %.0fs" % (i + 1, len(queries), time.time() - t0), flush=True)
        json.dump(base_order, io.open(cache, "w", encoding="utf-8"))
        print("[rerank] done %.0fs" % (time.time() - t0), flush=True)

    out = {}
    orders = {}
    plans = {"stack": ("none", 0), "stack_boost2": ("book", 2), "stack_group1": ("group", 1)}
    for name, (mode, per) in plans.items():
        rows = []
        orders[name] = []
        for i, q in enumerate(queries):
            order = base_order[i]
            if mode != "none":
                order = limit(order, mode, per, version_of, meta, 10)
            orders[name].append(order)
            r, m, n = score_one(q, order[:10], meta, 10)
            rows.append({"type": q["type"], "subtype": q["subtype"], "R": r, "MRR": m, "nDCG": n})
        out[name] = {"by_type": agg(rows), "by_subtype": agg(rows, "subtype")}
        a = out[name]["by_type"]["avg"]
        print("[%-16s] R=%.4f MRR=%.4f nDCG=%.4f" % (name, a[0], a[1], a[2]), flush=True)

    # 多样性：top-10 里出现了几本不同的书
    div = {}
    for name in plans:
        div[name] = round(sum(len({meta[d]["book"] for d in o[:10]}) for o in orders[name])
                          / len(orders[name]), 3)
    print("[diversity] %s" % json.dumps(div), flush=True)

    s = {name: {"R": out[name]["by_type"]["avg"][0], "MRR": out[name]["by_type"]["avg"][1],
                "nDCG": out[name]["by_type"]["avg"][2]} for name in plans}
    for name in ("stack_boost2", "stack_group1"):
        s["delta_" + name] = {m: round(s[name][m] - s["stack"][m], 4) for m in ("R", "MRR", "nDCG")}
    s["diversity"] = div
    out["summary"] = s
    print("\n[summary] %s" % json.dumps(s, ensure_ascii=False, indent=1), flush=True)
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s  总耗时 %.0fs" % (OUT, time.time() - t0))


def re_body(t, m):
    pre = "[书] " + m.get("book", "") if m["type"] == "book" else "[论文] " + m.get("title", "")
    if t.startswith(pre):
        return t[len(pre):].strip()
    import re
    return re.sub(r"^\[[^\]]*\]\s*", "", t, count=1).strip()


if __name__ == "__main__":
    main()