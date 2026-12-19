"""E3 小规模验证：在 9 本 gold 书内比较「原 bge-m3」与「MarginMSE LoRA」的 dense 单路。

不重编码全库，只重编码这 9 本书的块（约 1.2 万块），10 分钟内出结论。
"""

import io
import json
import pickle
import time
from pathlib import Path

import numpy as np

from .embedder import BGE

DATA = Path(__file__).resolve().parent.parent / "data"
IDX = DATA / "index_v2"
LORA = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\models\bge-m3-lora-margin")


def score_one(q, ranking, k=10):
    gold = set(q["gold_chunks"])
    rel = [1 if d in gold else 0 for d in ranking[:k]]
    recall = len([r for r in rel if r]) / max(1, min(len(gold), k))
    mrr = next((1.0 / (i + 1) for i, r in enumerate(rel) if r), 0.0)
    dcg = sum((2 ** r - 1) / np.log2(i + 2) for i, r in enumerate(rel[:k]))
    idcg = sum((2 ** r - 1) / np.log2(i + 2) for i, r in enumerate(sorted(rel, reverse=True)[:k]))
    return recall, mrr, (dcg / idcg if idcg else 0.0)


def rank_in_book(ids, vecs, qv, k=10):
    if len(ids) == 0:
        return []
    qv = qv / (np.linalg.norm(qv) + 1e-9)
    sims = vecs @ qv
    return [ids[j] for j in np.argsort(-sims)[:k]]


def main():
    t0 = time.time()
    qs = [q for q in (json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v3.jsonl", encoding="utf-8"))
          if q["type"] == "chapter"]
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    dvecs = np.load(IDX / "dense.npy", mmap_mode="r")
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))

    books = sorted({q["gold_books"][0] for q in qs})
    book_ids = {b: [i for i, m in enumerate(meta) if m.get("book") == b] for b in books}
    total = sum(len(v) for v in book_ids.values())
    print("[setup] books=%d chunks=%d %.0fs" % (len(books), total, time.time() - t0), flush=True)
    for b in books:
        print("  %5d  %s" % (len(book_ids[b]), b[:44]))

    # 1) 原模型：query 重编码，块向量直接用索引里的
    emb = BGE(device="cuda")
    qv0, _ = emb.encode([q["q"] for q in qs], batch_size=16, max_length=128)
    del emb
    import torch
    torch.cuda.empty_cache()

    rows = []
    for qi, q in enumerate(qs):
        ids = book_ids[q["gold_books"][0]]
        vec = np.asarray(dvecs[ids], dtype="float32")
        top = rank_in_book(ids, vec, np.asarray(qv0[qi]))
        r, m, n = score_one(q, top)
        rows.append({"q": q["q"], "R_base": r, "MRR_base": m, "nDCG_base": n})
    print("[base] R=%.4f %.0fs" % (sum(r["R_base"] for r in rows) / len(rows), time.time() - t0), flush=True)

    # 2) LoRA 模型：query 与块都重编码
    emb = BGE(device="cuda", lora_path=str(LORA))
    qv1, _ = emb.encode([q["q"] for q in qs], batch_size=16, max_length=128)
    all_ids = [i for b in books for i in book_ids[b]]
    bv, _ = emb.encode([texts[i] for i in all_ids], batch_size=16, max_length=512)
    del emb
    torch.cuda.empty_cache()
    off = {}
    s = 0
    for b in books:
        off[b] = (s, s + len(book_ids[b]))
        s += len(book_ids[b])

    for qi, q in enumerate(qs):
        ids = book_ids[q["gold_books"][0]]
        a, b2 = off[q["gold_books"][0]]
        top = rank_in_book(ids, bv[a:b2], np.asarray(qv1[qi]))
        r, m, n = score_one(q, top)
        rows[qi].update({"R_lora": r, "MRR_lora": m, "nDCG_lora": n})

    def agg(key):
        return round(sum(r[key] for r in rows) / len(rows), 4)

    out = {"n": len(rows), "chunks": total,
           "base": {"R": agg("R_base"), "MRR": agg("MRR_base"), "nDCG": agg("nDCG_base")},
           "lora": {"R": agg("R_lora"), "MRR": agg("MRR_lora"), "nDCG": agg("nDCG_lora")},
           "detail": rows}
    io.open(DATA / "eval_v3_margin.json", "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))

    print("\n[chapter 30 条，书内 dense 单路]")
    print("  原 bge-m3   R=%.3f  MRR=%.3f  nDCG=%.3f" % (out["base"]["R"], out["base"]["MRR"], out["base"]["nDCG"]))
    print("  MarginMSE   R=%.3f  MRR=%.3f  nDCG=%.3f" % (out["lora"]["R"], out["lora"]["MRR"], out["lora"]["nDCG"]))
    d = out["lora"]["R"] - out["base"]["R"]
    print("  差值 R=%+.3f  %s" % (d, "有效" if d > 0.01 else "无效/回退"))
    print("[done] %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
