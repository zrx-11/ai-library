"""检索器：dense / sparse / RRF / 书籍级聚合重排。"""
import json
import pickle
from collections import defaultdict

import faiss
import numpy as np

from . import config
from .faiss_io import read_index as read_faiss_index


def norm_scores(s):
    if not s:
        return {}
    lo, hi = min(s.values()), max(s.values())
    if hi - lo < 1e-9:
        return {k: 1.0 for k in s}
    return {k: (v - lo) / (hi - lo) for k, v in s.items()}


class Searcher:
    def __init__(self, load_sparse=True, index_dir=None, drop_dup_books=False,
                 load_bm25=False, collapse_versions=False, *, keep_dense=True):
        from pathlib import Path

        idx = Path(index_dir) if index_dir else config.INDEX
        self.index_dir = idx
        # 在线混合检索只查 FAISS，保留矩阵给明确使用它的离线实验。
        self.dense = np.load(idx / "dense.npy") if keep_dense else None
        self.index = read_faiss_index(idx / "dense.faiss")
        with open(idx / "meta.jsonl", encoding="utf-8") as f:
            self.meta = [json.loads(line) for line in f]
        if len(self.meta) != self.index.ntotal:
            raise ValueError("索引向量与元数据条数不一致，请核对本批次文件。")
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
        # 版本组：同一本书的多个副本 / 多语言版本 / 多版次（E11）。
        # 只在结果层折叠，不动索引——语言版本仍可读，只是不再霸榜。
        self.version_of = {}
        self.last_fold = {}
        if collapse_versions:
            vf = idx.parent / "book_versions.json"
            if vf.exists():
                j = json.loads(vf.read_text(encoding="utf-8"))
                for g in j.get("groups", []):
                    for m in g["members"]:
                        self.version_of[m] = g["group"]

    # ---------- 增量续接 ----------
    def apply_incremental(self, prev_n=None):
        """把磁盘上刚追加的一批并进内存，不重建整个 Searcher。

        只做四件事：faiss.add 新向量、meta/books 续接、lex/postings 续接、
        BM25 重读缓存。33 万条的 dense.npy 与 meta 不重新加载，省掉一次
        20 秒以上的冷启动；代价是调用方要在写入期间挡住并发查询。
        """
        idx = self.index_dir
        n = len(self.meta)
        if prev_n is None:
            prev_n = n
        if prev_n != n:
            raise ValueError("内存 %d 条与磁盘起点 %d 不一致，只能整只重建" % (n, prev_n))
        # 必须 copy：mmap 是只读的，faiss.normalize_L2 会原地写，直接传会 access violation
        vecs = np.array(np.load(idx / "dense.npy", mmap_mode="r")[prev_n:], dtype=np.float32, copy=True)
        new_meta = []
        with open(idx / "meta.jsonl", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i >= prev_n:
                    new_meta.append(json.loads(line))
        if len(vecs) != len(new_meta):
            raise ValueError("向量 %d 条、meta %d 条，不一致" % (len(vecs), len(new_meta)))
        if new_meta:
            faiss.normalize_L2(vecs)
            self.index.add(vecs)
            self.meta.extend(new_meta)
            for m in new_meta:
                self.books.setdefault(m["book"], []).append(m["id"])
            if self.lex is not None:
                lp = idx / "lexical_new.pkl"
                if lp.exists():
                    with open(lp, "rb") as f:
                        add = pickle.load(f)
                    if len(add) == len(new_meta):
                        base = len(self.lex)
                        self.lex.extend(add)
                        if self.postings is not None:
                            for i, w in enumerate(add):
                                for tok, val in w.items():
                                    self.postings[tok].append((base + i, val))
        if self.bm25 is not None:
            from .bm25_index import BM25
            self.bm25 = BM25(index_dir=idx, verbose=False)
        return {"added": len(new_meta), "ntotal": int(self.index.ntotal)}

    # ---------- 单路召回 ----------
    def dense_search(self, qvec, k=20, drop_books=None, drop_chunks=None, only_book=None):
        q = np.asarray(qvec, dtype=np.float32)
        q = q.reshape(1, -1) if q.ndim == 1 else q
        faiss.normalize_L2(q)
        dropb = self.drop_books if drop_books is None else drop_books
        dropc = self.drop_chunks if drop_chunks is None else drop_chunks
        fetch = k * 10 if (dropb or dropc or only_book is not None) else k
        scores, ids = self.index.search(q, fetch)
        out = {}
        for i, s in zip(ids[0], scores[0]):
            if i < 0:
                continue
            ii = int(i)
            if only_book is not None and self.meta[ii]["book"] != only_book:
                continue
            if dropb and self.meta[ii]["book"] in dropb:
                continue
            if dropc and ii in dropc:
                continue
            out[ii] = float(s)
            if len(out) >= k:
                break
        return out

    def sparse_search(self, qlex, k=20, drop_books=None, drop_chunks=None, only_book=None):
        score = defaultdict(float)
        for tok, w in qlex.items():
            for doc_id, dw in self.postings.get(tok, ()):
                score[doc_id] += w * dw
        dropb = self.drop_books if drop_books is None else drop_books
        dropc = self.drop_chunks if drop_chunks is None else drop_chunks
        if only_book is not None:
            score = {d: v for d, v in score.items() if self.meta[d]["book"] == only_book}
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

    @staticmethod
    def limit_per_book(ids, meta, per_book=2):
        """结果层配额：同一本书最多留 per_book 条。

        E11 的 group1/boost2 实验表明这会压低 R@10（.5933 → .4706），
        所以只作为浏览开关，默认关闭，不写进评测主口径。
        """
        if per_book is None or per_book <= 0:
            return list(ids)
        seen = defaultdict(int)
        out = []
        for i in ids:
            b = meta[i].get("book", "")
            if seen[b] >= per_book:
                continue
            seen[b] += 1
            out.append(i)
        return out

    def search(self, qvec, qlex, k=20, mode="rrf", weights=(1.0, 1.0),
               drop_books=None, drop_chunks=None, qtext=None, wa=0.6, wb=0.4,
               collapse=None, only_book=None):
        dropb = self.drop_books if drop_books is None else drop_books
        dropc = self.drop_chunks if drop_chunks is None else drop_chunks
        if collapse is None:
            collapse = False
        if mode == "hybrid":
            # 与评测脚本 evaluate_dedup_stack.docfuse 同口径：
            # BM25 与 dense 各取 5k 候选，min-max 归一后按 0.6 : 0.4 加权。
            if self.bm25 is None:
                raise RuntimeError("mode=hybrid 需要 Searcher(load_bm25=True)")
            if not (qtext or "").strip():
                raise ValueError("mode=hybrid 需要 qtext（BM25 走原文分词）")
            n = max(k * 4, 200)
            b = self.bm25.search(qtext, k=n, drop_books=dropb,
                                 drop_chunks=dropc, meta=self.meta, only_book=only_book)
            d = self.dense_search(qvec, k=n, drop_books=dropb, drop_chunks=dropc,
                                  only_book=only_book)
            nb, nd = norm_scores(b), norm_scores(d)
            fused = defaultdict(float)
            for i, v in nb.items():
                fused[i] += wa * v
            for i, v in nd.items():
                fused[i] += wb * v
            return self._finish(fused, k, collapse)
        d = self.dense_search(qvec, k=max(k * 3, 60), drop_books=dropb, drop_chunks=dropc,
                              only_book=only_book)
        s = (self.sparse_search(qlex, k=max(k * 3, 60), drop_books=dropb, drop_chunks=dropc,
                                only_book=only_book)
             if self.postings else {})
        if mode == "dense":
            res = d
        elif mode == "sparse":
            res = s
        else:
            res = self.book_boost(self.rrf([d, s], list(weights)))
        return self._finish(res, k, collapse)

    def _finish(self, scores, k, collapse):
        """排序、截断；折叠开启时把同一版本组的成员并成一条。

        只保留组内分数最高的那条，其余数量记在 last_fold[doc_id] 里，
        供接口层显示"另有 N 个版本"。
        """
        self.last_fold = {}
        if not collapse or not self.version_of:
            return dict(sorted(scores.items(), key=lambda x: -x[1])[:k])
        best = {}
        cnt = defaultdict(int)
        for doc_id, s in scores.items():
            g = self.version_of.get(self.meta[doc_id]["book"])
            key = ("g", g) if g is not None else ("d", doc_id)
            cnt[key] += 1
            if key not in best or s > best[key][1]:
                best[key] = (doc_id, s)
        for key, (doc_id, _) in best.items():
            if cnt[key] > 1:
                self.last_fold[doc_id] = cnt[key] - 1
        out = {did: s for _, (did, s) in best.items()}
        return dict(sorted(out.items(), key=lambda x: -x[1])[:k])
