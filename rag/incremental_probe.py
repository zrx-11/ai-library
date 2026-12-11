"""增量入库前后的检索对照：同一批查询跑两遍，比对 top-10 是否漂移。

用法：
    python -m rag.incremental_probe --out data/incoming/before.json
    ...  # 跑 rag.incremental add
    python -m rag.incremental_probe --out data/incoming/after.json --diff data/incoming/before.json

判定口径：旧查询的 top-10 文档 id 集合完全一致记作「零漂移」；只有新书的块
进入前 10 才算预期变化。混合检索与生产一致（BM25 + dense 6:4），不加重排，
便于把分数变化归因到索引本身。
"""
import argparse
import json
import time
from pathlib import Path

from . import config
from .embedder import BGE
from .search import Searcher

QUERIES = [
    "儒家思想的核心是什么",
    "杜甫 沉郁顿挫",
    "苏轼 豪放 词",
    "什么是注意力机制",
    "宋代商业繁荣的原因",
]
NEW_BOOK_QUERIES = ["豆棚闲话 介之推 妒妇", "范少伯 西施 五湖"]


def run(queries, topk=10):
    t0 = time.time()
    s = Searcher(index_dir=str(config.INDEX_V2), drop_dup_books=True, load_bm25=True)
    print("[probe] 索引 %d 块，%.0fs" % (len(s.meta), time.time() - t0), flush=True)
    emb = BGE(device="cuda")
    out = {}
    for q in queries:
        t1 = time.time()
        d, lex = emb.encode_queries([q])
        res = s.search(d[0], lex[0], k=topk, mode="hybrid", qtext=q, wa=0.6, wb=0.4)
        out[q] = [{"id": int(i), "book": s.meta[i]["book"], "score": round(float(v), 4),
                   "text": ""} for i, v in res.items()]
        print("  %-22s %d 条 %.2fs" % (q, len(res), time.time() - t1), flush=True)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--diff", default="", help="对照的 before.json")
    ap.add_argument("--topk", type=int, default=10)
    args = ap.parse_args(argv)

    queries = QUERIES + NEW_BOOK_QUERIES
    res = run(queries, args.topk)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[probe] 写入 %s" % args.out, flush=True)

    if args.diff:
        base = json.loads(Path(args.diff).read_text(encoding="utf-8"))
        print("\n查询                         前10命中  新增  漂移")
        for q in QUERIES:
            if q not in base:
                continue
            a = {x["id"] for x in base[q]}
            b = {x["id"] for x in res[q]}
            print("%-26s %6d %6d %6d" % (q, len(a & b), len(b - a), len(a - b)))
        print("\n新书相关查询：")
        for q in NEW_BOOK_QUERIES:
            books = [x["book"] for x in res[q][:5]]
            print("  %-22s top5 书目 %s" % (q, books))


if __name__ == "__main__":
    raise SystemExit(main())
