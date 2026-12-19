"""评测集泄漏检查：query 与其 gold 块文本的字符 8-gram 重合率。

用法：
    python -m rag.check_leak

判定口径：
    1. 先剔除 query 中出现的书名/作者片段（书名与作者是用户已知的合法线索）。
    2. 去标点、去空白、转小写后取 8-gram。
    3. 重合率 = |Q8 ∩ D8| / |Q8|。
    4. 判据：三类平均 < 15%，单条最高 < 30%。
"""

import io
import json
import pickle
import re

from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "data"
V3 = BASE / "corpus" / "eval_queries_v3.jsonl"
TEXTS = BASE / "corpus" / "chunk_texts.pkl"
OUT = BASE / "eval_v3_leak.json"

N = 8
SPLIT = re.compile(r"[^\w\u4e00-\u9fff]+")


def norm(s: str) -> str:
    s = s.lower()
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", s)


def grams(s: str) -> set:
    return {s[i:i + N] for i in range(max(0, len(s) - N + 1))}


def strip_books(q: str, books: list) -> str:
    for b in books:
        if not b:
            continue
        q = q.replace(b, " ")
        for part in SPLIT.split(b):
            if len(part) >= 4:
                q = q.replace(part, " ")
    return q


def main():
    qs = [json.loads(l) for l in io.open(V3, encoding="utf-8")]
    texts = pickle.load(open(TEXTS, "rb"))

    rows = []
    for x in qs:
        q2 = strip_books(x["q"], x.get("gold_books", []))
        qn = norm(q2)
        qg = grams(qn)
        if not qg:
            rows.append({"q": x["q"], "type": x["type"], "subtype": x["subtype"],
                         "rate": 0.0, "note": "query 过短"})
            continue
        dg = set()
        for cid in x.get("gold_chunks", []):
            if 0 <= cid < len(texts):
                dg |= grams(norm(texts[cid]))
        hit = qg & dg
        rows.append({"q": x["q"], "type": x["type"], "subtype": x["subtype"],
                     "rate": len(hit) / len(qg),
                     "hit_samples": sorted(hit)[:5]})

    # 汇总
    summary = {}
    for key in ("subtype", "type"):
        for g in sorted({r[key] for r in rows}):
            sub = [r["rate"] for r in rows if r[key] == g]
            summary.setdefault(key, {})[g] = {
                "n": len(sub),
                "mean": round(sum(sub) / len(sub), 4),
                "max": round(max(sub), 4),
            }
    all_mean = sum(r["rate"] for r in rows) / len(rows)
    all_max = max(r["rate"] for r in rows)

    worst = sorted(rows, key=lambda r: -r["rate"])[:8]

    out = {
        "n": len(rows),
        "all_mean": round(all_mean, 4),
        "all_max": round(all_max, 4),
        "summary": summary,
        "worst": worst,
        "rows": rows,
    }
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))

    print("n=%d  all_mean=%.4f  all_max=%.4f" % (len(rows), all_mean, all_max))
    for k, v in summary.items():
        print("[%s]" % k)
        for g, s in v.items():
            print("  %-12s n=%2d mean=%.4f max=%.4f" % (g, s["n"], s["mean"], s["max"]))
    print("worst:")
    for w in worst:
        print("  %.4f  %s [%s/%s]  hit=%s" % (w["rate"], w["q"][:44], w["type"], w["subtype"],
                                             w.get("hit_samples", [])[:3]))
    print("saved ->", OUT)


if __name__ == "__main__":
    main()
