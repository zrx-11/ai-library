"""书名识别：不用 gold，只看 query 文本，判断用户指的是书库里哪本。

规则打分（可解释、无需训练）：
  1. 书名清洗后切成 4~8 字的连续片段，出现在 query 里就计分
  2. 书名中的中文人名（作者）单独计分
  3. 英文书名按完整词匹配
"""

import io
import json
import re
from collections import defaultdict
from pathlib import Path

DATA = Path("D:/03-AI/codex/人工智能导论_大作业/ai-library/data")
IDX = DATA / "index_v2"


def norm(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^\u4e00-\u9fff a-z0-9]", "", s)
    return re.sub(r"\s+", "", s)


def book_name(b: str) -> str:
    b = re.sub(r"[《》]", "", b)
    b = re.sub(r"\[[^\]]*\]", " ", b)
    b = re.sub(r"\(z-library[^)]*\)", " ", b)
    return b.strip(" -_")


def frags(name: str, nmin=4, nmax=8):
    n = norm(name)
    out = set()
    for L in range(nmin, min(nmax, len(n)) + 1):
        for i in range(0, len(n) - L + 1):
            out.add(n[i:i + L])
    return out


def author_tokens(name: str):
    # 中文人名：2~4 个连续汉字，出现在"周志华"这类位置不好判，通用做法只取 2~3 字姓名的模式
    return set(re.findall(r"[\u4e00-\u9fff]{2,3}", name))


def main():
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    books = sorted({m.get("book", "") for m in meta})
    qs = [q for q in (json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v3.jsonl", encoding="utf-8"))
          if q["type"] == "chapter"]

    # 预处理书名片段；只为长度>=4 的书名建片段，避免噪声
    index = []
    for b in books:
        nm = book_name(b)
        if len(norm(nm)) < 4:
            continue
        index.append((b, frags(nm), author_tokens(nm)))

    rows = []
    for q in qs:
        qn = norm(q["q"])
        sc = defaultdict(float)
        for b, fs, au in index:
            hit = [f for f in fs if f in qn]
            if hit:
                # 最长命中片段长度决定权重
                sc[b] += max(len(f) for f in hit)
            for a in au:
                if a in qn:
                    sc[b] += len(a) * 0.6
        top = sorted(sc.items(), key=lambda x: -x[1])[:3]
        pred = top[0][0] if top and top[0][1] >= 6 else None
        ok = pred in set(q["gold_books"])
        rows.append({"q": q["q"], "pred": pred, "gold": q["gold_books"][0], "ok": ok,
                     "score": round(top[0][1], 1) if top else 0,
                     "top3": [(t[0][:24], round(t[1], 1)) for t in top]})

    hit = sum(r["ok"] for r in rows)
    print("书名识别 top1 命中 = %d/%d (%.1f%%)" % (hit, len(rows), 100 * hit / len(rows)))
    for r in rows:
        if not r["ok"]:
            print("  MISS  pred=%s  gold=%s  score=%.1f" % ((r["pred"] or "-")[:30], r["gold"][:30], r["score"]))
    io.open(DATA / "eval_book_router.json", "w", encoding="utf-8").write(
        json.dumps({"n": len(rows), "hit": hit, "detail": rows}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
