"""热更新实测：回滚旧批次 → 起 Searcher → 后台入库 → 切换 → 查询对照。

和 `incremental_probe.py` 的区别：那个只比对“磁盘追加前后”的检索结果，
这个把服务里真正会发生的动作走一遍——队列、文件锁、入库、重建 Searcher、
把查询句柄换掉，再对比换之前/换之后的 top-10。

用法（Windows，仓库根目录）：
  venv\\Scripts\\python.exe -m rag.hotindex_probe --rollback --text data\\incoming\\豆棚閒話.txt --book 豆棚閒話
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from rag import config as rc
from rag.hotindex import HotIndexer, default_job, read_hot_status

OLD_QUERIES = [
    "儒家思想的核心是什么",
    "杜甫 沉郁顿挫",
    "苏轼 豪放 词",
    "什么是注意力机制",
    "宋代商业繁荣的原因",
]
NEW_QUERIES = ["豆棚闲话 介之推 妒妇", "范少伯 西施 五湖"]


def build(emb, queries, k=10):
    from rag.search import Searcher

    s = Searcher(index_dir=str(rc.INDEX_V2), drop_dup_books=True, load_bm25=True)
    s.dense = None
    out = {}
    for q in queries:
        d, l = emb.encode([q], batch_size=1, max_length=128)
        hits = s.search(d[0], l[0], k=k, mode="hybrid", qtext=q)
        out[q] = [{"id": int(i), "book": s.meta[i]["book"]} for i in hits]
    return s, out


def main(argv=None):
    ap = argparse.ArgumentParser(description="热更新端到端实测")
    ap.add_argument("--text", default=str(rc.DATA / "incoming" / "豆棚閒話.txt"))
    ap.add_argument("--book", default="豆棚閒話")
    ap.add_argument("--rollback", action="store_true", help="先把最近一批增量回滚掉，从干净状态开跑")
    ap.add_argument("--out", default=str(rc.DATA / "incoming" / "hot_swap.json"))
    args = ap.parse_args(argv)

    from rag.incremental import read_status, rollback
    from rag.embedder import BGE

    if args.rollback:
        t = time.time()
        keep = rollback()
        print("[probe] 回滚到 %d 块，%.1fs" % (keep, time.time() - t))
        print("[probe] 回滚后状态：" + json.dumps({k: read_status()[k] for k in
                                                   ("meta", "dense", "faiss", "lexical", "texts", "bm25")}))

    t0 = time.time()
    emb = BGE(device="cuda")
    print("[probe] 载入 bge-m3 %.1fs" % (time.time() - t0))
    t1 = time.time()
    s, before = build(emb, OLD_QUERIES + NEW_QUERIES)
    n_before = int(s.index.ntotal)
    print("[probe] 建 Searcher %.1fs，ntotal=%d" % (time.time() - t1, n_before))

    holder = {"s": s}
    reload_s = {"seconds": 0.0}

    def on_done(res, seconds):
        # 与 app 的 _hot_done 同一条路径：不重建，把新块并进当前 Searcher。
        t = time.time()
        out = holder["s"].apply_incremental(int(res.get("prev_n") or 0) or None)
        reload_s["seconds"] = round(time.time() - t, 1)
        print("[probe] 并进内存 %.1fs，+%d 块，ntotal=%d"
              % (reload_s["seconds"], out["added"], out["ntotal"]))

    hk = HotIndexer(default_job, on_done=on_done)
    ok, msg = hk.submit(args.text, args.book, "古典", "cuda")
    print("[probe] submit:", ok, msg)
    t2 = time.time()
    last = ""
    while not hk.wait(2):
        st = hk.status()
        line = "%s %s" % (st["state"], st.get("stage", ""))
        if line != last:
            print("[probe] %5.1fs %s" % (time.time() - t2, line))
            last = line
    st = hk.status()
    add_seconds = round(time.time() - t2, 1)
    print("[probe] 入库结束：%s，%d 块，队列计时 %.1fs" % (st["state"], st["chunks"], add_seconds))

    s2 = holder["s"]
    after = {}
    for q in OLD_QUERIES + NEW_QUERIES:
        d, l = emb.encode([q], batch_size=1, max_length=128)
        hits = s2.search(d[0], l[0], k=10, mode="hybrid", qtext=q)
        after[q] = [{"id": int(i), "book": s2.meta[i]["book"]} for i in hits]

    drift = {}
    for q in OLD_QUERIES:
        a = {x["id"] for x in before[q]}
        b = {x["id"] for x in after[q]}
        drift[q] = {"same": len(a & b), "new": len(b - a), "gone": len(a - b)}
    newbook = {}
    for q in NEW_QUERIES:
        top5 = after[q][:5]
        newbook[q] = {"hit": sum(1 for x in top5 if x["book"] == args.book), "top1": top5[0]["book"] if top5 else ""}

    res = {"add_seconds": add_seconds, "reload_seconds": reload_s["seconds"],
           "chunks": st["chunks"], "state": st["state"], "error": st.get("error", ""),
           "drift": drift, "newbook": newbook,
           "ntotal_before": n_before, "ntotal_after": int(s2.index.ntotal),
           "counts": {k: read_status()[k] for k in ("meta", "dense", "faiss", "lexical", "texts", "bm25")},
           "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[probe] " + json.dumps({k: res[k] for k in ("add_seconds", "reload_seconds", "chunks", "drift", "newbook")},
                                  ensure_ascii=False))
    print("[probe] 写入", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
