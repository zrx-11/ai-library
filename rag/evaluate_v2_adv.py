"""v2 改进实验：(1) 融合权重网格 (2) 交叉编码器重排 + 按类型路由。

复用 evaluate_v2 的指标口径，输出到 data/eval_v2_adv.json。
"""
import gc
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch

from . import config
from .embedder import BGE
from .search import Searcher, norm_scores

DATA = Path(__file__).resolve().parent.parent / "data"
QFILE = DATA / "corpus" / "eval_queries_v2.jsonl"
IDX = DATA / "index_v2"
BOOKF = DATA / "corpus" / "book_chunks_v2.jsonl"
PAPF = DATA / "corpus" / "paper_chunks.jsonl"
OUT = DATA / "eval_v2_adv.json"

TYPES = ("book", "chapter", "content", "paper_title", "paper_topic")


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


def collect_texts(wanted):
    """按 id 顺序扫描两个块文件，只保留 wanted 里的文本。"""
    out = {}
    idx = 0
    for f in (BOOKF, PAPF):
        if not f.exists():
            continue
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                if idx in wanted:
                    out[idx] = json.loads(line).get("text", "")
                idx += 1
    return out


def fmt(res):
    rows = {}
    for t in TYPES:
        if res.get(t):
            rows[t] = tuple(np.mean(res[t], axis=0))
    avg = float(np.mean([v[0] for v in rows.values()])) if rows else 0.0
    return rows, avg


def main():
    queries = [json.loads(l) for l in open(QFILE, encoding="utf-8")]

    searcher = Searcher(index_dir=str(IDX))
    searcher.dense = None  # 释放 npy 备份，faiss 自有副本
    mem = searcher.meta

    emb = BGE(device="cuda")
    dvs, lxs = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)
    del emb
    gc.collect()
    torch.cuda.empty_cache()

    raw = []
    for dv, lx in zip(dvs, lxs):
        d = searcher.dense_search(dv, k=180)
        s = searcher.sparse_search(lx, k=180)
        raw.append((d, s))

    CONFIGS = [
        ("sparse", "s", None),
        ("rrf-1:1", "rrf", 1),
        ("rrf-1:2", "rrf", 2),
        ("rrf-1:4", "rrf", 4),
        ("rrf-1:8", "rrf", 8),
        ("score-a0.2", "sco", 0.2),
        ("score-a0.4", "sco", 0.4),
    ]

    def ranking(i, kind, param, k=50):
        d, s = raw[i]
        if kind == "s":
            return [x for x in sorted(s, key=lambda x: -s[x])][:k]
        if kind == "rrf":
            fused = Searcher.rrf([d, s], [1.0, float(param)])
            fused = searcher.book_boost(fused)
            return [x for x in sorted(fused, key=lambda x: -fused[x])][:k]
        dn = norm_scores(d)
        sn = norm_scores(s)
        sc = defaultdict(float)
        for key, v in dn.items():
            sc[key] += param * v
        for key, v in sn.items():
            sc[key] += (1 - param) * v
        return [x for x in sorted(sc, key=lambda x: -sc[x])][:k]

    result = {}
    print(f"{'method':12s} {'type':12s} {'R@10':>6s} {'MRR':>6s} {'nDCG':>6s}", flush=True)
    for name, kind, param in CONFIGS:
        res = defaultdict(list)
        for i, q in enumerate(queries):
            r = ranking(i, kind, param, k=10)
            rr_, mm_, nn_ = score_one(q, r, mem, 10)
            res[q["type"]].append((rr_, mm_, nn_))
        rows, avg = fmt(res)
        result[name] = {t: list(v) for t, v in rows.items()}
        result[name]["avg"] = avg
        for t, (r, m, n) in rows.items():
            print(f"{name:12s} {t:12s} {r:6.3f} {m:6.3f} {n:6.3f}", flush=True)
        print(f"{name:12s} {'avg':12s} {avg:6.3f}", flush=True)

    # ---------- 重排 ----------
    left = [raw[i][0] for i in range(len(queries))] + [raw[i][1] for i in range(len(queries))]
    from .search import Searcher as _S
    wanted = set()
    rr_cands = {}
    for tag, kind, param in [("sparse", "s", None), ("rrf-1:2", "rrf", 2)]:
        ids_list = [ranking(i, kind, param, k=50) for i in range(len(queries))]
        rr_cands[tag] = ids_list
        for lst in ids_list:
            wanted.update(lst)
    print(f"[rerank] unique docs={len(wanted)}", flush=True)
    texts = collect_texts(wanted)

    from .rerank import Reranker
    rr = Reranker(device="cuda", fp16=True)
    for tag in ("sparse", "rrf-1:2"):
        res = defaultdict(list)
        orders = []
        for i, q in enumerate(queries):
            ids = rr_cands[tag][i]
            docs = [texts.get(x, "") for x in ids]
            sc = rr.score(q["q"], docs, batch_size=16, max_length=448)
            order = [ids[j] for j in np.argsort(-sc)]
            orders.append(order)
            r_, m_, n_ = score_one(q, order[:10], mem, 10)
            res[q["type"]].append((r_, m_, n_))
        name = f"rerank({tag})"
        rows, avg = fmt(res)
        result[name] = {t: list(v) for t, v in rows.items()}
        result[name]["avg"] = avg
        for t, (r, m, n) in rows.items():
            print(f"{name:18s} {t:12s} {r:6.3f} {m:6.3f} {n:6.3f}", flush=True)
        print(f"{name:18s} {'avg':12s} {avg:6.3f}", flush=True)
        if tag == "sparse":
            # 类型路由：内容型和话题型用原生 sparse，其余用重排
            res2 = defaultdict(list)
            for i, q in enumerate(queries):
                if q["type"] in ("content", "paper_topic"):
                    top = ranking(i, "s", None, k=10)
                else:
                    top = orders[i][:10]
                r_, m_, n_ = score_one(q, top, mem, 10)
                res2[q["type"]].append((r_, m_, n_))
            rows, avg = fmt(res2)
            result["route(sparse)"] = {t: list(v) for t, v in rows.items()}
            result["route(sparse)"]["avg"] = avg
            for t, (r, m, n) in rows.items():
                print(f"{'route(sparse)':18s} {t:12s} {r:6.3f} {m:6.3f} {n:6.3f}", flush=True)
            print(f"{'route(sparse)':18s} {'avg':12s} {avg:6.3f}", flush=True)

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"[save] {OUT}", flush=True)


if __name__ == "__main__":
    main()
