"""检索器：dense / sparse / RRF / 书籍级聚合重排。"""
import json
import pickle
from collections import defaultdict

import faiss
import numpy as np

from . import config


def norm_scores(s):
    if not s:
        return {}
    lo, hi = min(s.values()), max(s.values())
    if hi - lo < 1e-9:
        return {k: 1.0 for k in s}
    return {k: (v - lo) / (hi - lo) for k, v in s.items()}


class Searcher:
    def __init__(self, load_sparse=True, index_dir=None):
        from pathlib import Path

        idx = Path(index_dir) if index_dir else config.INDEX
        self.dense = np.load(idx / "dense.npy")
        self.index = faiss.read_index(str(idx / "dense.faiss"))
        self.meta = [json.loads(l) for l in open(idx / "meta.jsonl", encoding="utf-8")]
        self.lex = None
        self.postings = None
        if load_sparse:
            with open(idx / "lexical.pkl", "rb") as f:
                self.lex = pickle.load(f)
            self.postings = defaultdict(list)
            for doc_id, w in enumerate(self.lex):
                for tok, val in w.items():
                    self.postings[tok].append((doc_id, val))
        self.books = {}
        for m in self.meta:
            self.books.setdefault(m["book"], []).append(m["id"])

    # ---------- 单路召回 ----------
    def dense_search(self, qvec, k=20):
        q = np.asarray(qvec, dtype=np.float32)
        q = q.reshape(1, -1) if q.ndim == 1 else q
        faiss.normalize_L2(q)
        scores, ids = self.index.search(q, k)
        return {int(i): float(s) for i, s in zip(ids[0], scores[0]) if i >= 0}

    def sparse_search(self, qlex, k=20):
        score = defaultdict(float)
        for tok, w in qlex.items():
            for doc_id, dw in self.postings.get(tok, ()):
                score[doc_id] += w * dw
        top = sorted(score.items(), key=lambda x: -x[1])[:k]
        return dict(top)

    # ---------- 融合 ----------
    @staticmethod
    def rrf(runs, weights=None, k=60):
        weights = weights or [1.0] * len(runs)
        score = defaultdict(float)
        for run, w in zip(runs, weights):
            for rank, doc_id in enumerate(sorted(run, key=lambda d: -run[d])):
                score[doc_id] += w / (k + rank + 1)
        return dict(score)

    def book_boost(self, scores, per_book=2, decay=0.35):
        """同一本书只保留若干高分块，其余按比例降权，避免单书霸榜。"""
        by_book = defaultdict(list)
        for doc_id, s in scores.items():
            by_book[self.meta[doc_id]["book"]].append((doc_id, s))
        out = {}
        for _, items in by_book.items():
            items.sort(key=lambda x: -x[1])
            for rank, (doc_id, s) in enumerate(items):
                out[doc_id] = s if rank < per_book else s * decay
        return out

    def search(self, qvec, qlex, k=20, mode="rrf", weights=(1.0, 1.0)):
        d = self.dense_search(qvec, k=max(k * 3, 60))
        s = self.sparse_search(qlex, k=max(k * 3, 60)) if self.postings else {}
        if mode == "dense":
            return dict(sorted(d.items(), key=lambda x: -x[1])[:k])
        if mode == "sparse":
            return dict(sorted(s.items(), key=lambda x: -x[1])[:k])
        fused = self.rrf([d, s], list(weights))
        fused = self.book_boost(fused)
        return dict(sorted(fused.items(), key=lambda x: -x[1])[:k])
