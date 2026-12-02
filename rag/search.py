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
    def __init__(self, load_sparse=True, index_dir=None, drop_dup_books=False,
                 load_bm25=False):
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
        # 语料去重：书目级（同一 PDF 被两套书名各解析一次）+ 块级（完全重复的正文）。
        # 明细见 rag/book_dedup.py、rag/chunk_dedup.py 与 data/dedup_manifest.json。
        self.drop_books = set()
        self.drop_chunks = set()
        if drop_dup_books:
            man = idx.parent / "dedup_manifest.json"
            if man.exists():
                j = json.loads(man.read_text(encoding="utf-8"))
                self.drop_books = set(j.get("drop_books", []))
                self.drop_chunks = set(j.get("drop_chunks", []))
            else:
                f = idx.parent / "book_dedup.json"
                if f.exists():
                    self.drop_books = set(json.loads(f.read_text(encoding="utf-8"))["keep_map"].keys())
        # BM25 倒排（生产侧与评测口径一致）。懒加载：只有显式要求时才构建/读缓存。
        self.bm25 = None
        if load_bm25:
            from .bm25_index import BM25
            self.bm25 = BM25(index_dir=idx)

    # ---------- 单路召回 ----------
    def dense_search(self, qvec, k=20, drop_books=None, drop_chunks=None):
        q = np.asarray(qvec, dtype=np.float32)
        q = q.reshape(1, -1) if q.ndim == 1 else q
        faiss.normalize_L2(q)
        dropb = self.drop_books if drop_books is None else drop_books
        dropc = self.drop_chunks if drop_chunks is None else drop_chunks
        fetch = k * 10 if (dropb or dropc) else k
        scores, ids = self.index.search(q, fetch)
        out = {}
        for i, s in zip(ids[0], scores[0]):
            if i < 0:
                continue
            ii = int(i)
            if dropb and self.meta[ii]["book"] in dropb:
                continue
            if dropc and ii in dropc:
                continue
            out[ii] = float(s)
            if len(out) >= k:
                break
        return out

    def sparse_search(self, qlex, k=20, drop_books=None, drop_chunks=None):
        score = defaultdict(float)
        for tok, w in qlex.items():
            for doc_id, dw in self.postings.get(tok, ()):
                score[doc_id] += w * dw
        dropb = self.drop_books if drop_books is None else drop_books
        dropc = self.drop_chunks if drop_chunks is None else drop_chunks
        if dropb:
            score = {d: v for d, v in score.items() if self.meta[d]["book"] not in dropb}
        if dropc:
            score = {d: v for d, v in score.items() if d not in dropc}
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

    def search(self, qvec, qlex, k=20, mode="rrf", weights=(1.0, 1.0),
               drop_books=None, drop_chunks=None, qtext=None, wa=0.6, wb=0.4):
        dropb = self.drop_books if drop_books is None else drop_books
        dropc = self.drop_chunks if drop_chunks is None else drop_chunks
        if mode == "hybrid":
            # 与评测脚本 evaluate_dedup_stack.docfuse 同口径：
            # BM25 与 dense 各取 5k 候选，min-max 归一后按 0.6 : 0.4 加权。
            if self.bm25 is None:
                raise RuntimeError("mode=hybrid 需要 Searcher(load_bm25=True)")
            if not (qtext or "").strip():
                raise ValueError("mode=hybrid 需要 qtext（BM25 走原文分词）")
            n = max(k * 4, 200)
            b = self.bm25.search(qtext, k=n, drop_books=dropb,
                                 drop_chunks=dropc, meta=self.meta)
            d = self.dense_search(qvec, k=n, drop_books=dropb, drop_chunks=dropc)
            nb, nd = norm_scores(b), norm_scores(d)
            fused = defaultdict(float)
            for i, v in nb.items():
                fused[i] += wa * v
            for i, v in nd.items():
                fused[i] += wb * v
            return dict(sorted(fused.items(), key=lambda x: -x[1])[:k])
        d = self.dense_search(qvec, k=max(k * 3, 60), drop_books=dropb, drop_chunks=dropc)
        s = (self.sparse_search(qlex, k=max(k * 3, 60), drop_books=dropb, drop_chunks=dropc)
             if self.postings else {})
        if mode == "dense":
            return dict(sorted(d.items(), key=lambda x: -x[1])[:k])
        if mode == "sparse":
            return dict(sorted(s.items(), key=lambda x: -x[1])[:k])
        fused = self.rrf([d, s], list(weights))
        fused = self.book_boost(fused)
        return dict(sorted(fused.items(), key=lambda x: -x[1])[:k])
