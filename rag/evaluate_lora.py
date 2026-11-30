"""微调后索引的评测：dense / sparse / RRF + 重排。"""
import json
import sys

import numpy as np

sys.path.insert(0, r"C:\Users\asus\Desktop\ai-library")

from rag import config
from rag.embedder import BGE
from rag.evaluate import load_queries, score_one
from rag.rerank import Reranker
from rag.search import Searcher

IDX = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\asus\Desktop\ai-library\data\index_lora"
LORA = sys.argv[2] if len(sys.argv) > 2 else r"C:\Users\asus\Desktop\ai-library\models\bge-m3-lora"


def run(tag, searcher, queries, dvs, lxs, mode, weights=None, rerank=False, cand_k=50):
    rr = Reranker(device="cuda") if rerank else None
    chunks = None
    if rerank:
        chunks = [json.loads(l)["text"] for l in open(config.CHUNKS, encoding="utf-8")]
    res = {"book": [], "chapter": [], "content": []}
    for q, dv, lx in zip(queries, dvs, lxs):
        cand = searcher.search(dv, lx, k=cand_k if rerank else 10, mode=mode, weights=weights)
        ids = list(cand.keys())
        if rerank:
            docs = [chunks[i] for i in ids]
            sc = rr.score(q["q"], docs, batch_size=8, max_length=448)
            ids = [ids[i] for i in np.argsort(-sc)][:10]
        r, m, n = score_one(q, ids, searcher, 10)
        res[q["type"]].append((r, m, n))
    print(f"--- {tag} ---")
    rs = []
    for t, rows in res.items():
        if rows:
            r, m, n = np.mean(rows, axis=0)
            rs.append((t, r, m, n))
            print(f"{t:8s} R={r:.3f} MRR={m:.3f} nDCG={n:.3f}")
    print(f"{'avg':8s} R={np.mean([x[1] for x in rs]):.3f} "
          f"MRR={np.mean([x[2] for x in rs]):.3f} nDCG={np.mean([x[3] for x in rs]):.3f}")


def main():
    queries = load_queries()
    searcher = Searcher(index_dir=IDX)
    emb = BGE(device="cuda", lora_path=LORA)
    dvs, lxs = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)
    for mode, w in [("dense", None), ("sparse", None), ("rrf", (1, 2))]:
        run(f"lora-{mode}", searcher, queries, dvs, lxs, mode, w)
    run("lora-rrf12 + rerank", searcher, queries, dvs, lxs, "rrf", (1, 2), rerank=True)


if __name__ == "__main__":
    main()
