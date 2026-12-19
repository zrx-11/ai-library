"""修正分类：论文的 book 字段等于标题，被误判进"单书内部"。按 type 重新统计。"""

import io
import json
import pickle
import re
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\data")
IDX = DATA / "index_v2"
MIN_LEN = 30
SERIES_PREFIX = ("hello-algo",)


def body(t, m):
    pre = "[书] " + m.get("book", "") if m["type"] == "book" else "[论文] " + m.get("title", "")
    if t.startswith(pre):
        return t[len(pre):].strip()
    return re.sub(r"^\[[^\]]*\]\s*", "", t, count=1).strip()


def is_series(name):
    return any(name.startswith(p) for p in SERIES_PREFIX)


def main():
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    dropped = set(json.load(io.open(DATA / "book_dedup.json", encoding="utf-8"))["keep_map"].keys())

    buckets = defaultdict(list)
    for i, m in enumerate(meta):
        if m["book"] in dropped:
            continue
        b = body(texts[i], m)
        if len(b) >= MIN_LEN:
            buckets[b].append(i)

    cat_blocks = defaultdict(int)
    cat_groups = defaultdict(int)
    inner_size = Counter()
    for b, ids in buckets.items():
        if len(ids) < 2:
            continue
        types = {meta[i]["type"] for i in ids}
        books = {meta[i]["book"] for i in ids if meta[i]["type"] == "book"}
        books.discard("")
        if types == {"paper"} or (not books):
            cat = "paper"
        elif len(books) == 1:
            cat = "inner"
            inner_size[len(ids)] += 1
        elif all(is_series(x) for x in books):
            cat = "series"
        else:
            cat = "cross"
        cat_groups[cat] += 1
        cat_blocks[cat] += len(ids) - 1

    print("修正后的分类（按 type 区分论文）：")
    for k in ("inner", "series", "cross", "paper"):
        print("  %-7s 组 %6d  冗余块 %6d" % (k, cat_groups[k], cat_blocks[k]))
    print("  合计   组 %6d  冗余块 %6d" % (sum(cat_groups.values()), sum(cat_blocks.values())))
    print("\ninner 组大小分布: %s" % dict(sorted(inner_size.items())[:6]))

    # inner 里块数与书数分布：一本书出现几次
    per_book = Counter()
    for b, ids in buckets.items():
        if len(ids) < 2:
            continue
        books = {meta[i]["book"] for i in ids if meta[i]["type"] == "book"}
        if len(books) == 1:
            per_book[list(books)[0]] += len(ids) - 1
    print("\ninner 冗余块最集中的 10 本书：")
    for bk, n in per_book.most_common(10):
        print("  %5d 块  %s" % (n, bk[:50]))

    out = {"category": {k: {"groups": cat_groups[k], "redundant": cat_blocks[k]}
                        for k in ("inner", "series", "cross", "paper")},
           "inner_top_books": [{"book": b, "n": n} for b, n in per_book.most_common(20)]}
    io.open(DATA / "inner_reclass.json", "w", encoding="utf-8").write(
        json.dumps(out, ensure_ascii=False, indent=2))
    print("\n[save] data/inner_reclass.json")


if __name__ == "__main__":
    main()
