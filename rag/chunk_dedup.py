"""块级完全重复检测。

书目去重处理的是"整本书被解析两次"。这里查另一件事：
同一段正文在索引里出现多次——可能来自同书的不同解析版本，也可能来自跨书转载。

判定：块正文（剥掉 `[书] 书名 ` / `[论文] 标题 | ...` 前缀）的 md5 完全相同。
短块（正文 < 30 字）跳过，避免页码、图表标题这类噪声。

产物 data/chunk_dedup_stat.json
"""

import io
import json
import pickle
import re
from collections import defaultdict
from pathlib import Path

DATA = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\data")
IDX = DATA / "index_v2"
OUT = DATA / "chunk_dedup_stat.json"

MIN_LEN = 30


def body(t, m):
    if m["type"] == "book":
        pre = "[书] " + m.get("book", "")
    else:
        pre = "[论文] " + m.get("title", "")
    if t.startswith(pre):
        return t[len(pre):].strip()
    # 前缀可能因书名/标题字段不全而对不上，退化为去掉第一个方括号段
    return re.sub(r"^\[[^\]]*\]\s*", "", t, count=1).strip()


def main():
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    keep_map = json.load(io.open(DATA / "book_dedup.json", encoding="utf-8"))["keep_map"]

    buckets = defaultdict(list)
    skipped = 0
    for i, m in enumerate(meta):
        b = body(texts[i], m)
        if len(b) < MIN_LEN:
            skipped += 1
            continue
        buckets[b].append(i)
    print("[scan] 块 %d，跳过短块 %d，唯一正文 %d"
          % (len(meta), skipped, len(buckets)), flush=True)

    groups = [(b, ids) for b, ids in buckets.items() if len(ids) > 1]
    total_dup = sum(len(ids) - 1 for _, ids in groups)
    print("[dup] 重复组 %d，冗余块 %d（占全部 %.2f%%）"
          % (len(groups), total_dup, 100.0 * total_dup / len(meta)), flush=True)

    # 已被书目去重覆盖的部分
    covered = 0
    fresh = []
    for b, ids in groups:
        by_book = defaultdict(list)
        for i in ids:
            by_book[meta[i]["book"] or meta[i].get("title", "")].append(i)
        n_dup = len(ids) - 1
        n_covered = sum(len(v) - 1 for k, v in by_book.items() if k in keep_map)
        covered += n_covered
        if n_dup - n_covered > 0:
            fresh.append((b, ids, n_dup - n_covered))

    print("[cover] 已被书目去重覆盖 %d 块；净新增 %d 块（占全部 %.2f%%）"
          % (covered, total_dup - covered, 100.0 * (total_dup - covered) / len(meta)), flush=True)

    # 跨书重复：同一段正文出现在多本不同的书
    cross = 0
    cross_groups = []
    for b, ids, net in fresh:
        books = {meta[i]["book"] for i in ids if meta[i]["type"] == "book"}
        books.discard("")
        if len(books) > 1:
            cross += net
            cross_groups.append((b, ids, sorted({meta[i]["book"] for i in ids})))
    print("[cross] 跨书重复组 %d，冗余块 %d" % (len(cross_groups), cross), flush=True)

    cross_groups.sort(key=lambda x: -len(x[1]))
    print("\n跨书重复 top 15：")
    for b, ids, books in cross_groups[:15]:
        print("  %d 块 | %s" % (len(ids), " / ".join(x[:26] for x in books[:3])))
        print("      %s" % b[:70].replace("\n", " "))

    # 同书内、但不在 keep_map 里的重复（即该书没被整本删掉，但内部有重复块）
    inner = []
    for b, ids, net in fresh:
        books = {meta[i]["book"] for i in ids}
        books.discard("")
        if len(books) == 1:
            inner.append((b, ids))
    print("\n[inner] 单书内部重复组 %d，冗余块 %d"
          % (len(inner), sum(len(ids) - 1 for _, ids in inner)), flush=True)

    out = {
        "total_chunks": len(meta),
        "skipped_short": skipped,
        "unique_bodies": len(buckets),
        "dup_groups": len(groups),
        "redundant_chunks": total_dup,
        "covered_by_book_dedup": covered,
        "fresh_redundant": total_dup - covered,
        "cross_book_groups": len(cross_groups),
        "cross_book_redundant": cross,
        "inner_groups": len(inner),
        "inner_redundant": sum(len(ids) - 1 for _, ids in inner),
        "cross_top": [{"n": len(ids), "books": books[:5], "text": b[:120]}
                      for b, ids, books in cross_groups[:30]],
        "inner_top": [{"n": len(ids), "book": meta[ids[0]]["book"], "text": b[:120]}
                      for b, ids in sorted(inner, key=lambda x: -len(x[1]))[:30]],
    }
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("\n[save] %s" % OUT)


if __name__ == "__main__":
    main()
