"""E11 异名同书：书名不同但正文高度重合的书对（词级 Jaccard）。

E8 的指纹用"前 3 块 + 后 3 块"的 md5，碰上"分块边界移位 + OCR 差异"就失效。
这里换成整本书的抽样词集合，对排版不敏感。

用法：
    python -m rag.book_near_dup
产物：
    data/book_near_dup.json
"""
import io
import json
import re
import time
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from . import config

POINTS = (0.1, 0.3, 0.5, 0.7, 0.9)
SPAN = 2000
THRESH = 0.18          # 收集阈值，最终判定阈值由人工抽检确定
OUT = config.DATA / "book_near_dup.json"


def word_set(text):
    import jieba
    out = set()
    L = len(text)
    for p in POINTS:
        c = int(L * p)
        seg = text[max(0, c - SPAN // 2): c + SPAN // 2]
        out |= {w for w in jieba.cut(seg) if len(w.strip()) >= 2}
    return out


def main():
    t0 = time.time()
    body = defaultdict(list)
    for line in io.open(config.CORPUS / "book_chunks_v2.jsonl", encoding="utf-8"):
        x = json.loads(line)
        body[x.get("book", "")].append(x.get("text", ""))
    # 已在 E8 删掉的书不再参与，只看"E8 之后仍有重复"的那部分
    drop = set()
    man = config.DATA / "dedup_manifest.json"
    if man.exists():
        drop = set(json.load(io.open(man, encoding="utf-8")).get("drop_books", []))
    print("[load] books=%d drop=%d %.0fs"
          % (len(body), len(drop), time.time() - t0), flush=True)

    texts, sets, sizes = {}, {}, {}
    for b, parts in body.items():
        if b in drop or len(parts) < 5:
            continue
        pre = "[书] " + b + " "
        clean = [p[len(pre):] if p.startswith(pre) else p for p in parts]
        t = re.sub(r"\s+", "", "".join(clean))
        texts[b] = t
        sets[b] = word_set(t)
        sizes[b] = len(parts)
    print("[sig] books=%d %.0fs" % (len(sets), time.time() - t0), flush=True)

    pairs = []
    names = list(sets)
    for i in range(len(names)):
        a = names[i]
        sa = sets[a]
        for j in range(i + 1, len(names)):
            b = names[j]
            sb = sets[b]
            inter = len(sa & sb)
            if not inter:
                continue
            jac = inter / (len(sa) + len(sb) - inter)
            if jac >= THRESH:
                pairs.append({"a": a, "b": b, "jaccard": round(jac, 4),
                              "chunks_a": sizes[a], "chunks_b": sizes[b],
                              "chars_a": len(texts[a]), "chars_b": len(texts[b])})
    pairs.sort(key=lambda x: -x["jaccard"])
    json.dump({"threshold": THRESH, "points": list(POINTS), "span": SPAN,
               "n_books": len(sets), "pairs": pairs},
              io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[done] pairs=%d %.0fs -> %s" % (len(pairs), time.time() - t0, OUT), flush=True)
    for p in pairs[:12]:
        print("  %.3f %4d/%4d  %s || %s"
              % (p["jaccard"], p["chunks_a"], p["chunks_b"],
                 p["a"][:26], p["b"][:26]), flush=True)


if __name__ == "__main__":
    main()