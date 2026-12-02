"""BM25 倒排索引（生产侧）：口径与评测脚本 rag/bm25_eval.py 一致。

jieba 分词 + crc32 词项 id + k1=1.2 / b=0.75，无停用词加权之外的特殊处理。
首次构建约 2-4 分钟，结果缓存为 index_v2/bm25_post.pkl，之后加载约 10 秒。
"""
import gc
import math
import pickle
import time
from array import array
from collections import defaultdict
from pathlib import Path
from zlib import crc32

from . import config

K1, B = 1.2, 0.75
STOP = {
    "的", "了", "是", "和", "与", "在", "有", "为", "对", "从", "到", "上", "下",
    "中", "this", "the", "of", "and", "in", "to", "for", "a", "an", "is", "are",
    "we", "it", "that", "with", "as", "by", "on", "be", "not",
}


def _h(w):
    return crc32(w.encode("utf-8")) & 0x7FFFFFFF


def tok_ids(text):
    import jieba
    ids = array("I")
    for w in jieba.cut(text.lower()):
        w = w.strip()
        if not w or w in STOP:
            continue
        ids.append(_h(w))
    return ids


class BM25:
    def __init__(self, index_dir=None, verbose=True):
        idx = Path(index_dir) if index_dir else config.INDEX_V2
        self.cache = idx / "bm25_post.pkl"
        self.toks = config.CORPUS / "bm25_tokens.pkl"
        t0 = time.time()
        if self.cache.exists():
            with open(self.cache, "rb") as f:
                j = pickle.load(f)
            self.post = j["post"]
            self.idf = j["idf"]
            self.dl = j["dl"]
            self.avgdl = j["avgdl"]
            if verbose:
                print("[bm25] cache load %d terms %.1fs"
                      % (len(self.post), time.time() - t0), flush=True)
            return
        if not self.toks.exists():
            raise FileNotFoundError(
                "缺少 %s，先跑 python -m rag.bm25_eval 生成词表" % self.toks)
        with open(self.toks, "rb") as f:
            docs = pickle.load(f)
        n = len(docs)
        dl = array("I")
        post = defaultdict(lambda: [array("I"), array("H")])
        for did, ids in enumerate(docs):
            dl.append(len(ids))
            cnt = {}
            for t in ids:
                cnt[t] = cnt.get(t, 0) + 1
            for t, c in cnt.items():
                post[t][0].append(did)
                post[t][1].append(c if c < 65535 else 65535)
            if did and did % 50000 == 0 and verbose:
                print("[bm25] %d/%d %.0fs" % (did, n, time.time() - t0), flush=True)
        del docs
        gc.collect()
        avgdl = sum(dl) / max(n, 1)
        idf = {t: math.log(1 + (n - len(p[0]) + 0.5) / (len(p[0]) + 0.5))
               for t, p in post.items()}
        self.post = dict(post)
        self.idf = idf
        self.dl = dl
        self.avgdl = avgdl
        with open(self.cache, "wb") as f:
            pickle.dump({"post": self.post, "idf": idf, "dl": dl, "avgdl": avgdl},
                        f, protocol=4)
        if verbose:
            print("[bm25] built docs=%d terms=%d avgdl=%.1f %.0fs"
                  % (n, len(self.post), avgdl, time.time() - t0), flush=True)

    def search(self, query, k=50, drop_books=None, drop_chunks=None, meta=None,
               only_book=None):
        sc = defaultdict(float)
        post, idf, dl, avgdl = self.post, self.idf, self.dl, self.avgdl
        for t in tok_ids(query):
            pl = post.get(t)
            if not pl:
                continue
            w_idf = idf[t]
            for did, tf in zip(pl[0], pl[1]):
                sc[did] += w_idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * dl[did] / avgdl))
        if only_book is not None and meta is not None:
            sc = {d: v for d, v in sc.items() if meta[d]["book"] == only_book}
        if drop_books and meta is not None:
            sc = {d: v for d, v in sc.items() if meta[d]["book"] not in drop_books}
        if drop_chunks:
            sc = {d: v for d, v in sc.items() if d not in drop_chunks}
        return dict(sorted(sc.items(), key=lambda x: -x[1])[:k])