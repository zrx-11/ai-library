"""走真实 HTTP 的热更新实测：起服务 → 预热 → 上传 txt → 等热切换 → 再检索。

和 `hotindex_probe.py` 的区别：那个在单进程里直接调函数；这个连 Flask 一起跑，
验证的是“用户点上传”这一条真实路径：/api/upload_book → 后台队列 → /api/rag_status
里看到 hot=done → /api/rag_search 能搜到新书，全程不重启进程。

用法（先停掉已有的 5077 服务）：
  venv\\Scripts\\python.exe -m rag.hotindex_http_probe --rollback
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

from rag import config as rc

OLD_QUERIES = [
    "儒家思想的核心是什么",
    "杜甫 沉郁顿挫",
    "苏轼 豪放 词",
    "什么是注意力机制",
    "宋代商业繁荣的原因",
]
NEW_QUERIES = ["豆棚闲话 介之推 妒妇", "范少伯 西施 五湖"]


def search(base, q, k=10):
    r = requests.post(base + "/api/rag_search", json={"q": q, "k": k, "rerank": False}, timeout=120)
    r.raise_for_status()
    j = r.json()
    return [{"id": h["id"], "book": h.get("book", "")} for h in j.get("hits", [])], j.get("ms", 0)


def wait_state(base, want, timeout):
    t0 = time.time()
    last = ""
    while time.time() - t0 < timeout:
        try:
            j = requests.get(base + "/api/rag_status", timeout=10).json()
        except Exception:
            time.sleep(1)
            continue
        st = j.get("state")
        if st != last:
            print("[http] %5.1fs rag=%s hot=%s" % (time.time() - t0, st, (j.get("hot") or {}).get("state")), flush=True)
            last = st
        if st in want:
            return j
        time.sleep(1)
    raise TimeoutError("等 %s 超时（最后 %s）" % (want, last))


def main(argv=None):
    ap = argparse.ArgumentParser(description="HTTP 层热更新实测")
    ap.add_argument("--port", type=int, default=5099)
    ap.add_argument("--text", default=str(rc.DATA / "incoming" / "豆棚閒話.txt"))
    ap.add_argument("--book", default="豆棚閒話")
    ap.add_argument("--rollback", action="store_true")
    ap.add_argument("--out", default=str(rc.DATA / "incoming" / "hot_http.json"))
    args = ap.parse_args(argv)

    from rag.incremental import read_status, rollback

    if args.rollback:
        t = time.time()
        keep = rollback()
        print("[http] 回滚到 %d 块，%.1fs" % (keep, time.time() - t), flush=True)

    base = "http://127.0.0.1:%d" % args.port
    env = dict(os.environ, PORT=str(args.port), AILIB_WARMUP="0", AILIB_HOST="127.0.0.1")
    log = open(Path(args.out).with_suffix(".log"), "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "app.py"], env=env, stdout=log, stderr=subprocess.STDOUT)

    try:
        for _ in range(60):
            try:
                requests.get(base + "/api/rag_status", timeout=3)
                break
            except Exception:
                time.sleep(1)
        else:
            raise RuntimeError("服务没起来，看 %s" % log.name)

        t0 = time.time()
        requests.post(base + "/api/rag_warmup", timeout=10)
        j = wait_state(base, {"ready", "error"}, 400)
        print("[http] 预热 %.1fs，note=%s" % (time.time() - t0, j.get("note", "")), flush=True)
        if j.get("state") != "ready":
            raise RuntimeError("索引没就绪：" + str(j.get("error")))

        before = {q: search(base, q)[0] for q in OLD_QUERIES + NEW_QUERIES}

        t1 = time.time()
        with open(args.text, "rb") as f:
            r = requests.post(base + "/api/upload_book",
                              files={"file": (Path(args.text).name, f, "text/plain")}, timeout=120)
        up = r.json()
        print("[http] 上传返回 %.1fs：%s" % (time.time() - t1, json.dumps(up, ensure_ascii=False)), flush=True)

        t2 = time.time()
        j = wait_state(base, {"ready"}, 600)
        while (j.get("hot") or {}).get("state") not in ("done", "error"):
            time.sleep(2)
            j = requests.get(base + "/api/rag_status", timeout=10).json()
        print("[http] 入库+切换 %.1fs，hot=%s" % (time.time() - t2, json.dumps(j.get("hot"), ensure_ascii=False)), flush=True)

        after = {q: search(base, q)[0] for q in OLD_QUERIES + NEW_QUERIES}
        drift = {}
        for q in OLD_QUERIES:
            a = {x["id"] for x in before[q]}
            b = {x["id"] for x in after[q]}
            drift[q] = {"same": len(a & b), "new": len(b - a), "gone": len(a - b)}
        newbook = {}
        for q in NEW_QUERIES:
            top5 = after[q][:5]
            newbook[q] = {"hit": sum(1 for x in top5 if x["book"] == args.book),
                          "top1": top5[0]["book"] if top5 else ""}

        res = {"upload_response": up, "index_seconds": round(time.time() - t2, 1),
               "hot": j.get("hot"), "reload_seconds": j.get("reload_seconds"),
               "last_batch": j.get("last_batch"), "drift": drift, "newbook": newbook,
               "counts": {k: read_status()[k] for k in ("meta", "dense", "faiss", "lexical", "texts", "bm25")},
               "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print("[http] 结果 " + json.dumps({k: res[k] for k in ("index_seconds", "reload_seconds", "drift", "newbook")},
                                          ensure_ascii=False), flush=True)
        print("[http] 写入 " + args.out, flush=True)
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except Exception:
            proc.kill()
        log.close()


if __name__ == "__main__":
    raise SystemExit(main())
