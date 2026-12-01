"""E2b：书名路由下的对照。

四种检索（只评 chapter 型 30 条，gold_books 当作已知书名）：
  1. book_flat        : 书内 BM25+dense(6:4) → top50 → top10
  2. book_flat_rerank : 同上 + 交叉编码器重排
  3. book_hier        : 书内章级 top5 → 章内块融合 → top10
  4. book_hier_rerank : 同上 + 重排
对照：全库平铺最优 .4478（E1）

目的：判断结构先验的增益来自「书名→书」还是「书→章」。
"""

import io
import json
import pickle
import time
from collections import defaultdict
from pathlib import Path

import faiss
import numpy as np

from .embedder import BGE
from .evaluate_v3_bm25 import build_index, search as bm25_search
from .search import norm_scores
from .rerank import Reranker

DATA = Path(__file__).resolve().parent.parent / "data"
IDX, IDX3 = DATA / "index_v2", DATA / "index_v3"
OUT = DATA / "eval_v3_bookroute.json"


def score_one(q, ranking, k=10):
    gold = set(q["gold_chunks"])
    rel = [1 if d in gold else 0 for d in ranking[:k]]
    recall = len([r for r in rel if r]) / max(1, min(len(gold), k))
    mrr = next((1.0 / (i + 1) for i, r in enumerate(rel) if r), 0.0)
    dcg = sum((2 ** r - 1) / np.log2(i + 2) for i, r in enumerate(rel[:k]))
    idcg = sum((2 ** r - 1) / np.log2(i + 2) for i, r in enumerate(sorted(rel, reverse=True)[:k]))
    return recall, mrr, (dcg / idcg if idcg else 0.0)


def fuse(dense, bm, k=50):
    dn, bn = norm_scores(dense), norm_scores(bm)
    sc = defaultdict(float)
    for i, v in bn.items():
        sc[i] += 0.6 * v
    for i, v in dn.items():
        sc[i] += 0.4 * v
    return [x for x in sorted(sc, key=lambda x: -sc[x])][:k]


def main():
    t0 = time.time()
    qs = [q for q in (json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v3.jsonl", encoding="utf-8"))
          if q["type"] == "chapter"]
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    dvecs = np.load(IDX / "dense.npy", mmap_mode="r")
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    entries = [json.loads(l) for l in io.open(IDX3 / "chapter_meta.jsonl", encoding="utf-8")]
    cvecs = np.load(IDX3 / "chapter_dense.npy")

    book_ids = defaultdict(list)
    for i, m in enumerate(meta):
        book_ids[m.get("book", "")].append(i)
    ent_of_book = defaultdict(list)
    for j, e in enumerate(entries):
        ent_of_book[e["book"]].append(j)

    post, idf, dl, avgdl = build_index(t0)

    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in qs], batch_size=16, max_length=128)
    del emb
    qn = [np.asarray(v, dtype="float32") / (np.linalg.norm(v) + 1e-9) for v in dvs]

    rows = []
    for qi, q in enumerate(qs):
        t1 = time.time()
        gold_books = set(q["gold_books"])
        cand = [i for i in range(len(meta)) if meta[i].get("book") in gold_books]
        cand_set = set(cand)
        dense_flat = {c: float(s) for c, s in zip(cand, np.asarray(dvecs[cand]) @ qn[qi])}
        bll = bm25_search(q, post, idf, dl, avgdl, k=20000)
        bm_flat = {i: 1.0 / (j + 1) for j, i in enumerate(bll) if i in cand_set}

        flat50 = fuse(dense_flat, bm_flat, 50)

        # 书内章级：只在该书的章向量里算
        book_ents = ent_of_book.get(next(iter(gold_books)), []) if len(gold_books) == 1 else []
        if book_ents:
            sims = cvecs[book_ents] @ qn[qi]
            top5 = [book_ents[j] for j in np.argsort(-sims)[:5]]
            chap_keys = {(entries[j]["book"], entries[j]["chapter"]) for j in top5}
            allowed = {i for i in cand if (meta[i].get("book", ""), (meta[i].get("chapter") or "").strip()) in chap_keys}
        else:
            allowed = set()
        if not allowed:
            allowed = cand_set
        hier50 = fuse({i: dense_flat.get(i, 0.0) for i in allowed},
                      {i: bm_flat.get(i, 0.0) for i in allowed}, 50)
        r_f, m_f, n_f = score_one(q, flat50[:10])
        r_h, m_h, n_h = score_one(q, hier50[:10])
        rows.append({"q": q["q"], "n_book": len(cand), "n_hier": len(allowed),
                     "R_flat": r_f, "MRR_flat": m_f, "nDCG_flat": n_f,
                     "R_hier": r_h, "MRR_hier": m_h, "nDCG_hier": n_h,
                     "flat50": flat50, "hier50": hier50, "sec": round(time.time() - t1, 1)})
        print("  [%02d] flat R=%.2f  hier R=%.2f  cand=%d/%d %.1fs" % (
            qi + 1, r_f, r_h, len(cand), len(allowed), time.time() - t1), flush=True)

    rr = Reranker(device="cuda", fp16=True)
    for qi, (r, q) in enumerate(zip(rows, qs)):
        for tag in ("flat", "hier"):
            ids = r["%s50" % tag]
            scs = rr.score(q["q"], [texts[x] for x in ids], batch_size=16, max_length=448)
            order = [ids[j] for j in np.argsort(-scs)][:10]
            R, M, N = score_one(q, order)
            r["R_%s_re" % tag], r["MRR_%s_re" % tag], r["nDCG_%s_re" % tag] = R, M, N
        print("  [%02d] flat_re R=%.2f  hier_re R=%.2f" % (qi + 1, r["R_flat_re"], r["R_hier_re"]), flush=True)

    def agg(key):
        return round(sum(r[key] for r in rows) / len(rows), 4)

    out = {
        "n": len(rows), "full_corpus_best": 0.4478,
        "book_flat": {"R": agg("R_flat"), "MRR": agg("MRR_flat"), "nDCG": agg("nDCG_flat")},
        "book_flat_rerank": {"R": agg("R_flat_re"), "MRR": agg("MRR_flat_re"), "nDCG": agg("nDCG_flat_re")},
        "book_hier": {"R": agg("R_hier"), "MRR": agg("MRR_hier"), "nDCG": agg("nDCG_hier")},
        "book_hier_rerank": {"R": agg("R_hier_re"), "MRR": agg("MRR_hier_re"), "nDCG": agg("nDCG_hier_re")},
        "avg_book_chunks": round(sum(r["n_book"] for r in rows) / len(rows), 1),
        "avg_hier_chunks": round(sum(r["n_hier"] for r in rows) / len(rows), 1),
        "detail": [{k: v for k, v in r.items() if not k.endswith("50")} for r in rows],
    }
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))

    print("\n[chapter 30 条]")
    print("  全库平铺最优        R=0.448")
    print("  书内平铺(融合)      R=%.3f  MRR=%.3f  nDCG=%.3f" % tuple(
        [out["book_flat"][k] for k in ("R", "MRR", "nDCG")]))
    print("  书内平铺(重排)      R=%.3f  MRR=%.3f  nDCG=%.3f" % tuple(
        [out["book_flat_rerank"][k] for k in ("R", "MRR", "nDCG")]))
    print("  书内两级(融合)      R=%.3f  MRR=%.3f  nDCG=%.3f" % tuple(
        [out["book_hier"][k] for k in ("R", "MRR", "nDCG")]))
    print("  书内两级(重排)      R=%.3f  MRR=%.3f  nDCG=%.3f" % tuple(
        [out["book_hier_rerank"][k] for k in ("R", "MRR", "nDCG")]))
    print("  平均书内块=%.0f  平均两级候选=%.0f" % (out["avg_book_chunks"], out["avg_hier_chunks"]))
    print("[done] %.0fs -> %s" % (time.time() - t0, OUT))


if __name__ == "__main__":
    main()
