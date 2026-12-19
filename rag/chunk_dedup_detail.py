"""块级重复的细化分析：只看书目去重后保留的书，分系列内 / 跨书，并检查 gold 冲突。

关键问题：41,232 块完全重复，但其中多少来自 hello-algo 这类"同一本书的多个语言分支"，
多少是真正的跨书转载；删这些块会不会打掉评测集的 gold。
"""

import io
import json
import pickle
import re
from collections import defaultdict
from pathlib import Path

DATA = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\data")
IDX = DATA / "index_v2"
OUT = DATA / "chunk_dedup_detail.json"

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
    keep_map = json.load(io.open(DATA / "book_dedup.json", encoding="utf-8"))["keep_map"]
    queries = [json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v3.jsonl",
                                              encoding="utf-8")]

    dropped = set(keep_map.keys())
    alive = [i for i, m in enumerate(meta) if m["book"] not in dropped]
    print("[scope] 保留书/论文块 %d（剔除书目去重的 %d 块）"
          % (len(alive), len(meta) - len(alive)), flush=True)

    buckets = defaultdict(list)
    for i in alive:
        b = body(texts[i], meta[i])
        if len(b) >= MIN_LEN:
            buckets[b].append(i)

    groups = [(b, ids) for b, ids in buckets.items() if len(ids) > 1]
    redundant = sum(len(ids) - 1 for _, ids in groups)
    print("[dup] 组 %d，冗余块 %d，占保留块 %.2f%%"
          % (len(groups), redundant, 100.0 * redundant / len(alive)), flush=True)

    # 分类：系列内 / 真跨书 / 单书内 / 论文
    cat = {"series": [0, 0], "cross_book": [0, 0], "inner": [0, 0], "paper": [0, 0]}
    cross_pairs = defaultdict(int)
    for b, ids in groups:
        n = len(ids) - 1
        books = {meta[i]["book"] for i in ids if meta[i]["type"] == "book"}
        books.discard("")
        if not books:
            cat["paper"][0] += 1
            cat["paper"][1] += n
            continue
        if len(books) == 1:
            cat["inner"][0] += 1
            cat["inner"][1] += n
            continue
        if all(is_series(x) for x in books):
            cat["series"][0] += 1
            cat["series"][1] += n
        else:
            cat["cross_book"][0] += 1
            cat["cross_book"][1] += n
            pair = " × ".join(sorted(x[:22] for x in books)[:3])
            cross_pairs[pair] += n

    for k, v in cat.items():
        print("  %-11s 组 %6d  冗余块 %6d" % (k, v[0], v[1]), flush=True)

    print("\n跨书重复 top 12（已排除 hello-algo 系列）：")
    for pair, n in sorted(cross_pairs.items(), key=lambda x: -x[1])[:12]:
        print("  %5d 块  %s" % (n, pair))

    # gold 冲突：评测集 gold_chunks 有多少会落在"可删块"里
    deletable = set()
    for b, ids in groups:
        keep = min(ids)
        for i in ids:
            if i != keep:
                deletable.add(i)

    conflicts, conflict_gold = [], 0
    for q in queries:
        hit = [g for g in q["gold_chunks"] if g in deletable]
        if hit:
            conflicts.append({"q": q["q"][:34], "type": q["type"], "n_gold": len(q["gold_chunks"]),
                              "n_hit": len(hit)})
            conflict_gold += len(hit)
    print("\n[gold] 会被块级去重打掉的 query %d / %d，gold 块 %d 个"
          % (len(conflicts), len(queries), conflict_gold))
    for c in conflicts[:12]:
        print("   %-34s %-11s gold %d 中 %d 个可删" % (c["q"], c["type"], c["n_gold"], c["n_hit"]))

    # 若保留 gold 块，实际可删量
    real = deletable - {g for q in queries for g in q["gold_chunks"]}
    print("\n[net] 保住 gold 后可删块 %d（占保留块 %.2f%%）"
          % (len(real), 100.0 * len(real) / len(alive)), flush=True)

    out = {"alive_chunks": len(alive), "groups": len(groups), "redundant": redundant,
           "category": {k: {"groups": v[0], "redundant": v[1]} for k, v in cat.items()},
           "cross_pairs_top": [{"pair": p, "n": n}
                               for p, n in sorted(cross_pairs.items(), key=lambda x: -x[1])[:20]],
           "gold_conflicts": conflicts, "net_deletable": len(real)}
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s" % OUT)


if __name__ == "__main__":
    main()
