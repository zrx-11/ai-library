"""书名识别 v2：交叉编码器打分。

对每条 query，把 905 本书的清洗书名逐个送 bge-reranker 打分，取 top1。
与规则版（片段匹配，10% 命中）对比。

判据（预注册修订记录）：top1 >= 80% 通过；60~80% 需优化；< 60% 回退。
"""

import io
import json
import re
import time
from pathlib import Path

import numpy as np

from .rerank import Reranker

DATA = Path(__file__).resolve().parent.parent / "data"
IDX = DATA / "index_v2"
OUT = DATA / "eval_book_router_v2.json"


def clean_book(b: str) -> str:
    b = re.sub(r"[《》]", " ", b)
    b = re.sub(r"\[[^\]]*\]", " ", b)
    b = re.sub(r"\(z-library[^)]*\)", " ", b)
    b = re.sub(r"z-library|1lib\.sk|z-lib\.sk", " ", b, flags=re.I)
    b = re.sub(r"[-_]+", " ", b)
    b = re.sub(r"\s+", " ", b).strip()
    return b[:80]


def main():
    t0 = time.time()
    meta_ids = set()
    books = []
    with io.open(IDX / "meta.jsonl", encoding="utf-8") as f:
        for line in f:
            m = json.loads(line)
            if m.get("type") != "book":
                continue
            b = m.get("book", "")
            if b and b not in meta_ids:
                meta_ids.add(b)
                books.append(b)
    btexts = [clean_book(b) for b in books]
    print("[load] books=%d %.0fs" % (len(books), time.time() - t0), flush=True)

    qs = [q for q in (json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v3.jsonl", encoding="utf-8"))
          if q["type"] == "chapter"]

    rr = Reranker(device="cuda", fp16=True)
    rows = []
    for qi, q in enumerate(qs):
        scs = rr.score(q["q"], btexts, batch_size=32, max_length=128)
        scs = np.asarray(scs)
        order = np.argsort(-scs)[:5]
        pred = books[int(order[0])]
        top = [(books[int(j)], round(float(scs[j]), 3)) for j in order]
        rows.append({
            "q": q["q"],
            "pred": pred,
            "gold": q["gold_books"][0],
            "ok1": pred in set(q["gold_books"]),
            "ok3": any(books[int(j)] in set(q["gold_books"]) for j in order[:3]),
            "ok5": any(books[int(j)] in set(q["gold_books"]) for j in order[:5]),
            "score": round(float(scs[order[0]]), 3),
            "top5": top,
        })
        print("  [%02d] %s  score=%.3f  %s" % (qi + 1, "OK " if rows[-1]["ok1"] else "MISS",
                                                rows[-1]["score"], clean_book(pred)[:40]), flush=True)

    n = len(rows)
    hit1 = sum(r["ok1"] for r in rows)
    hit3 = sum(r["ok3"] for r in rows)
    hit5 = sum(r["ok5"] for r in rows)
    scores = [r["score"] for r in rows]
    print("\n书名识别 v2：top1 %d/%d = %.1f%%  top3=%.1f%%  top5=%.1f%%" % (
        hit1, n, 100 * hit1 / n, 100 * hit3 / n, 100 * hit5 / n))
    print("分数分位：min=%.3f p25=%.3f 中位=%.3f p75=%.3f max=%.3f" % (
        min(scores), float(np.percentile(scores, 25)), float(np.median(scores)),
        float(np.percentile(scores, 75)), max(scores)))

    # 判据
    if hit1 / n >= 0.80:
        verdict = "通过"
    elif hit1 / n >= 0.60:
        verdict = "部分成立，需优化"
    else:
        verdict = "回退"
    print("判据（top1>=80%%）：%s" % verdict)

    io.open(OUT, "w", encoding="utf-8").write(
        json.dumps({"n": n, "top1": hit1, "top3": hit3, "top5": hit5, "verdict": verdict,
                    "detail": rows}, ensure_ascii=False, indent=2))
    print("[done] %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
