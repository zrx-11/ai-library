"""同名书重复入库的规模：按 id 区间切分同名书的多个副本。"""

import io
import json
import pickle
import re
from collections import defaultdict
from pathlib import Path

DATA = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\data")
IDX = DATA / "index_v2"
MIN_LEN = 30


def body(t, m):
    pre = "[书] " + m.get("book", "") if m["type"] == "book" else "[论文] " + m.get("title", "")
    if t.startswith(pre):
        return t[len(pre):].strip()
    return re.sub(r"^\[[^\]]*\]\s*", "", t, count=1).strip()


def main():
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    dropped = set(json.load(io.open(DATA / "book_dedup.json", encoding="utf-8"))["keep_map"].keys())

    by_book = defaultdict(list)
    for i, m in enumerate(meta):
        if m["book"] in dropped:
            continue
        if m["type"] == "book":
            by_book[m["book"]].append(i)

    # 同一本书的 id 是否分成多个不连续区间（说明被解析多次）
    split_books = []
    for bk, ids in by_book.items():
        if len(ids) < 20:
            continue
        gaps = [ids[j + 1] - ids[j] for j in range(len(ids) - 1)]
        big = [g for g in gaps if g > 2000]
        if big:
            split_books.append((bk, len(ids), len(big) + 1, max(big)))
    split_books.sort(key=lambda x: -x[1])
    print("[split] 有 %d 本书的 id 分成多个大区间（>2000 间隔）" % len(split_books))
    print("%-46s %8s %6s %10s" % ("书名", "块数", "区间数", "最大间隔"))
    for bk, n, nseg, g in split_books[:15]:
        print("%-46s %8d %6d %10d" % (bk[:46], n, nseg, g))

    total_split = sum(x[1] for x in split_books)
    print("\n这些书合计 %d 块，占保留书块 %.1f%%" % (total_split, 100.0 * total_split / sum(len(v) for v in by_book.values())))

    # 对最大的一本，按区间统计每段块数
    print("\n分段示例：")
    for bk, n, nseg, _ in split_books[:3]:
        ids = by_book[bk]
        segs = []
        start = ids[0]
        prev = ids[0]
        for i in ids[1:]:
            if i - prev > 2000:
                segs.append((start, prev))
                start = i
            prev = i
        segs.append((start, prev))
        print("  %s" % bk[:44])
        for a, b in segs:
            print("    id %6d–%6d : %5d 块" % (a, b, len([x for x in ids if a <= x <= b])))

    out = {"split_books": [{"book": b, "n": n, "segs": s} for b, n, s, _ in split_books[:30]],
           "total_split_chunks": total_split}
    io.open(DATA / "split_books.json", "w", encoding="utf-8").write(
        json.dumps(out, ensure_ascii=False, indent=2))
    print("\n[save] data/split_books.json")


if __name__ == "__main__":
    main()
