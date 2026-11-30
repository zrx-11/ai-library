"""在 RRF 召回的候选上做交叉编码器重排，对比指标。"""
import json

import numpy as np

from . import config
from .embedder import BGE
from .evaluate import load_queries, score_one
from .rerank import Reranker
from .search import Searcher


def main():
    chunks = [json.loads(l) for l in open(config.CHUNKS, encoding="utf-8")]
    texts = [c["text"] for c in chunks]
    searcher = Searcher()
    queries = load_queries()
    emb = BGE(device="cuda")
    dvs, lxs = emb.encode([q["q"] for q in queries], batch_size=16, max_length=128)
    rr = Reranker(device="cuda")

    for tag, mode, weights, cand_k in [
        ("rrf12", "rrf", (1, 2), 50),
        ("dense", "dense", None, 50),
    ]:
        res = {"book": [], "chapter": [], "content": []}
        for q, dv, lx in zip(queries, dvs, lxs):
            cand = searcher.search(dv, lx, k=cand_k, mode=mode, weights=weights)
            ids = list(cand.keys())
            docs = [texts[i] for i in ids]
            sc = rr.score(q["q"], docs, batch_size=8, max_length=448)
            order = [ids[i] for i in np.argsort(-sc)][:10]
            r, m, n = score_one(q, order, searcher, 10)
            res[q["type"]].append((r, m, n))
        print(f"--- rerank on {tag} ---")
        rs = []
        for t, rows in res.items():
            if rows:
                r, m, n = np.mean(rows, axis=0)
                rs.append(r)
                print(f"{t:8s} {r:6.3f} {m:6.3f} {n:6.3f}")
        print(f"{'avgR':8s} {np.mean(rs):6.3f}")


if __name__ == "__main__":
    main()
