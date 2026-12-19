"""BM25 基线评测：jieba 分词 + 自实现倒排，与 bge-m3 学习型稀疏同口径对比。

评测口径与 evaluate_v2 一致（5 类 query、R@10/MRR/nDCG）。
产物 data/eval_bm25.json。
"""
import gc
import json
import math
import pickle
import time
from array import array
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from zlib import crc32

DATA = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\data")
BOOKF = DATA / "corpus" / "book_chunks_v2.jsonl"
PAPF = DATA / "corpus" / "paper_chunks.jsonl"
QFILE = DATA / "corpus" / "eval_queries_v2.jsonl"
OUT = DATA / "eval_bm25.json"
TOKS = DATA / "corpus" / "bm25_tokens.pkl"

K1, B = 1.2, 0.75
STOP = {"的", "了", "是", "和", "与", "在", "有", "为", "对", "从", "到", "上", "下",
        "中", "this", "the", "of", "and", "in", "to", "for", "a", "an", "is", "are",
        "we", "it", "that", "with", "as", "by", "on", "be", "not"}


def h(w):
    return crc32(w.encode("utf-8")) & 0x7FFFFFFF


def tok_ids(text):
    import jieba
    ids = array("I")
    for w in jieba.cut(text.lower()):
        w = w.strip()
        if not w or w in STOP:
            continue
        ids.append(h(w))
    return ids


def work(batch):
    import jieba
    jieba.initialize()
    return [tok_ids(t) for t in batch]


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
    return recall, mrr, (dcg(rel, k) / idcg if idcg else 0.0)


def load_texts():
    texts = []
    for f in (BOOKF, PAPF):
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                texts.append(json.loads(line)["text"])
    return texts


def main():
    t0 = time.time()
    if TOKS.exists():
        docs = pickle.load(open(TOKS, "rb"))
        print(f"[load] tokens {len(docs)} from cache", flush=True)
    else:
        texts = load_texts()
        print(f"[load] texts {len(texts)}", flush=True)
        batches = [texts[i:i + 8000] for i in range(0, len(texts), 8000)]
        docs = []
        with Pool(8) as pool:
            for i, ids in enumerate(pool.imap(work, batches), 1):
                docs.extend(ids)
                if i % 5 == 0:
                    print(f"  tok {i}/{len(batches)} {time.time()-t0:.0f}s", flush=True)
        del texts
        gc.collect()
        pickle.dump(docs, open(TOKS, "wb"), protocol=4)
        print(f"[tok] done {len(docs)} in {time.time()-t0:.0f}s", flush=True)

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
    avgdl = sum(dl) / max(n, 1)
    idf = {t: math.log(1 + (n - len(p[0]) + 0.5) / (len(p[0]) + 0.5)) for t, p in post.items()}
    print(f"[bm25] docs={n} terms={len(post)} avgdl={avgdl:.1f} {time.time()-t0:.0f}s", flush=True)

    queries = [json.loads(l) for l in open(QFILE, encoding="utf-8")]
    meta = [json.loads(l) for l in open(DATA / "index_v2" / "meta.jsonl", encoding="utf-8")]
    res = defaultdict(list)
    for q in queries:
        sc = defaultdict(float)
        for t in tok_ids(q["q"]):
            p = post.get(t)
            if not p:
                continue
            i_t = idf[t]
            for j in range(len(p[0])):
                d = p[0][j]
                tf = p[1][j]
                sc[d] += i_t * tf * (K1 + 1) / (tf + K1 * (1 - B + B * dl[d] / avgdl))
        top = sorted(sc.items(), key=lambda x: -x[1])[:10]
        ids = [d for d, _ in top]
        r, m, nd = score_one(q, ids, meta, 10)
        res[q["type"]].append((r, m, nd))

    print(f"{'method':10s} {'type':12s} {'R@10':>6s} {'MRR':>6s} {'nDCG':>6s}", flush=True)
    out = {}
    for t, rows in res.items():
        avg = tuple(sum(x[i] for x in rows) / len(rows) for i in range(3))
        out[t] = list(avg)
        print(f"{'bm25':10s} {t:12s} {avg[0]:6.3f} {avg[1]:6.3f} {avg[2]:6.3f}", flush=True)
    out["avg"] = sum(v[0] for k, v in out.items() if k != "avg") / len(res)
    print(f"{'bm25':10s} {'avg':12s} {out['avg']:6.3f}", flush=True)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"[done] {time.time()-t0:.0f}s -> {OUT}", flush=True)


if __name__ == "__main__":
    main()
