"""E2：章级两级检索评测（只对 chapter 型 query）。

管线：
    query → 章级向量 top-5 → 章内候选块 → BM25+dense(6:4) 融合 → top-50 → 重排 → top-10
对照：
    平铺（E1 的最优配置，直接引用 data/eval_v3.json 的 chapter 值）+ 两级（无重排 / 有重排）
"""

import io
import json
import time
from collections import defaultdict
from pathlib import Path

import faiss
from . import faiss_io
import numpy as np

from .embedder import BGE
from .evaluate_v3_bm25 import build_index, search as bm25_search
from .search import norm_scores, Searcher
from .rerank import Reranker

DATA = Path(__file__).resolve().parent.parent / "data"
IDX = DATA / "index_v2"
IDX3 = DATA / "index_v3"
QFILE = DATA / "corpus" / "eval_queries_v3.jsonl"
OUT = DATA / "eval_v3_hier.json"


def score_one(q, ranking, meta, k=10):
    gold = set(q["gold_chunks"])
    rel = [1 if d in gold else 0 for d in ranking[:k]]
    recall = len([r for r in rel if r]) / max(1, min(len(gold), k))
    mrr = 0.0
    for i, r in enumerate(rel):
        if r:
            mrr = 1.0 / (i + 1)
            break
    dcg = sum((2 ** r - 1) / np.log2(i + 2) for i, r in enumerate(rel[:k]))
    idcg = sum((2 ** r - 1) / np.log2(i + 2) for i, r in enumerate(sorted(rel, reverse=True)[:k]))
    return recall, mrr, (dcg / idcg if idcg else 0.0)


def main():
    t0 = time.time()
    queries = [json.loads(l) for l in io.open(QFILE, encoding="utf-8")]
    qs = [q for q in queries if q["type"] == "chapter"]

    entries = [json.loads(l) for l in io.open(IDX3 / "chapter_meta.jsonl", encoding="utf-8")]
    ch_index = faiss_io.read_index(str(IDX3 / "chapter_faiss"))
    print("[load] chapter entries=%d %.0fs" % (len(entries), time.time() - t0), flush=True)

    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    dense_index = faiss_io.read_index(str(IDX / "dense.faiss"))
    ch_to_ids = defaultdict(list)
    for i, m in enumerate(meta):
        c = (m.get("chapter") or "").strip()
        if c:
            ch_to_ids[(m.get("book", ""), c)].append(i)
    print("[load] block index=%d chapters=%d %.0fs" % (len(meta), len(ch_to_ids), time.time() - t0), flush=True)

    post, idf, dl, avgdl = build_index(t0)

    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in qs], batch_size=16, max_length=128)
    del emb

    flat_chapter = json.load(io.open(DATA / "eval_v3.json", encoding="utf-8"))["rerank(bm25+dense-6:4)"]["by_type"]["chapter"][0]

    rows = []
    for qi, q in enumerate(qs):
        qv = dvs[qi].reshape(1, -1).astype("float32")
        faiss.normalize_L2(qv)
        _, ch_ids = ch_index.search(qv, 5)
        allowed = set()
        for ci in ch_ids[0]:
            e = entries[int(ci)]
            allowed.update(ch_to_ids.get((e["book"], e["chapter"]), []))
        D, I = dense_index.search(qv, 2000)
        dense = {int(i): float(d) for d, i in zip(D[0], I[0]) if int(i) in allowed}
        bll = bm25_search(q, post, idf, dl, avgdl, k=3000)
        bm = {i: 1.0 / (j + 1) for j, i in enumerate(bll) if i in allowed}

        dn, bn = norm_scores(dense), norm_scores(bm)
        sc = defaultdict(float)
        for i, v in bn.items():
            sc[i] += 0.6 * v
        for i, v in dn.items():
            sc[i] += 0.4 * v
        fused = [x for x in sorted(sc, key=lambda x: -sc[x])]
        top10 = fused[:10]
        cand50 = fused[:50]
        r1, m1, n1 = score_one(q, top10, meta, 10)
        rows.append({"q": q["q"], "subtype": q["subtype"], "R_no": r1, "MRR_no": m1, "nDCG_no": n1,
                     "n_allowed": len(allowed), "cand50": cand50})

    import pickle
    texts_list = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    print("[load] chunk texts=%d %.0fs" % (len(texts_list), time.time() - t0), flush=True)

    rr = Reranker(device="cuda", fp16=True)
    for r, q in zip(rows, qs):
        docs = [texts_list[x] for x in r["cand50"]]
        scs = rr.score(q["q"], docs, batch_size=16, max_length=448)
        order = [r["cand50"][j] for j in np.argsort(-scs)][:10]
        r2, m2, n2 = score_one(q, order, meta, 10)
        r["R_re"], r["MRR_re"], r["nDCG_re"] = r2, m2, n2

    def agg(key):
        return round(sum(r[key] for r in rows) / len(rows), 4)

    out = {
        "n": len(rows),
        "flat": flat_chapter,
        "hier_no_rerank": {"R": agg("R_no"), "MRR": agg("MRR_no"), "nDCG": agg("nDCG_no")},
        "hier_rerank": {"R": agg("R_re"), "MRR": agg("MRR_re"), "nDCG": agg("nDCG_re")},
        "avg_candidates": round(sum(r["n_allowed"] for r in rows) / len(rows), 1),
        "detail": [{k: v for k, v in r.items() if k != "cand50"} for r in rows],
    }
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))

    print("\n[chapter 30 条]")
    print("  平铺(最优配置)      R=%.3f" % flat_chapter)
    print("  两级(无重排)        R=%.3f  MRR=%.3f  nDCG=%.3f" % (out["hier_no_rerank"]["R"], out["hier_no_rerank"]["MRR"], out["hier_no_rerank"]["nDCG"]))
    print("  两级(重排)          R=%.3f  MRR=%.3f  nDCG=%.3f" % (out["hier_rerank"]["R"], out["hier_rerank"]["MRR"], out["hier_rerank"]["nDCG"]))
    print("  平均候选块数        %.1f" % out["avg_candidates"])
    print("[done] %.0fs -> %s" % (time.time() - t0, OUT))


if __name__ == "__main__":
    main()
