"""书目去重：识别、判定保留方、检查评测集引用。

判定方法：每本书取 (块数, 前 3 块正文 md5, 后 3 块正文 md5) 做指纹。
正文要去掉 `[书] 书名 ` 前缀，否则同一本书因书名写法不同会漏判。

保留规则（按优先级）：
1. 评测集 gold_books 引用的那本一定保留；
2. 否则保留块数多的；
3. 块数相同保留 id 靠前（先入库）的。

产物 data/book_dedup.json
"""

import ast
import hashlib
import io
import json
import pickle
from collections import defaultdict
from pathlib import Path

DATA = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\data")
IDX = DATA / "index_v2"
OUT = DATA / "book_dedup.json"


def body(t, book):
    pre = "[书] " + book
    if t.startswith(pre):
        return t[len(pre):].strip()
    return t.strip()


def main():
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    queries = [json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v3.jsonl",
                                              encoding="utf-8")]

    by_book = defaultdict(list)
    for m in meta:
        if m["type"] == "book":
            by_book[m["book"]].append(m["id"])
    for b in by_book:
        by_book[b].sort()

    fp = {}
    for book, ids in by_book.items():
        h = hashlib.md5()
        h.update(("%d|" % len(ids)).encode())
        picks = ids[:3] + ids[-3:]
        for i in picks:
            h.update(body(texts[i], book).encode("utf-8", "ignore"))
            h.update(b"\x00")
        fp[book] = h.hexdigest()

    groups = defaultdict(list)
    for b, f in fp.items():
        groups[f].append(b)

    gold = set()
    for q in queries:
        gb = ast.literal_eval(q["gold_books"]) if isinstance(q["gold_books"], str) else q["gold_books"]
        gold.update(gb)

    dup_groups = [(f, bs) for f, bs in groups.items() if len(bs) > 1]
    print("[dup groups] %d" % len(dup_groups))
    removed, keep_map, report = [], {}, []
    for f, bs in sorted(dup_groups, key=lambda x: -sum(len(by_book[b]) for b in x[1])):
        sizes = [len(by_book[b]) for b in bs]
        gold_hit = [b for b in bs if b in gold]
        if len(set(sizes)) > 1:
            print("  [尺寸不同，跳过] %s" % [(b[:34], len(by_book[b])) for b in bs])
            continue
        # 定保留方
        if gold_hit:
            keep = gold_hit[0]
        else:
            keep = min(bs, key=lambda b: by_book[b][0])
        for b in bs:
            if b != keep:
                keep_map[b] = keep
                removed.append((b, keep, len(by_book[b])))
        report.append({"keep": keep, "drop": [b for b in bs if b != keep],
                       "n_chunks": len(by_book[keep]),
                       "gold_referenced": bool(gold_hit)})
        print("  保留 %-36s %6d 块 | 删除 %s"
              % (keep[:36], len(by_book[keep]), [b[:30] for b in bs if b != keep]))

    total_dup = sum(n for _, _, n in removed)
    print("\n[summary] 重复组 %d，删除书目 %d，删除块 %d / 337322 = %.2f%%"
          % (len(report), len(removed), total_dup, 100.0 * total_dup / len(meta)))

    # 评测集 gold 落在被删书里的情况
    bad = []
    for q in queries:
        gb = ast.literal_eval(q["gold_books"]) if isinstance(q["gold_books"], str) else q["gold_books"]
        hit = [g for g in gb if g in keep_map]
        if hit:
            bad.append({"q": q["q"][:30], "gold": hit})
    print("[gold in dropped] %d 条 query" % len(bad))
    for x in bad[:10]:
        print("   ", x)

    json.dump({"keep_map": keep_map, "groups": report,
               "removed_chunks": total_dup, "gold_conflicts": bad},
              io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("[save] %s" % OUT)


if __name__ == "__main__":
    main()
