"""inner 类重复的结构分析：判断能否用规则扩展到"形态相同的页眉水印"。"""

import io
import json
import pickle
import re
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\data")
IDX = DATA / "index_v2"
OUT = DATA / "inner_struct.json"
MIN_LEN = 30


def body(t, m):
    pre = "[书] " + m.get("book", "") if m["type"] == "book" else "[论文] " + m.get("title", "")
    if t.startswith(pre):
        return t[len(pre):].strip()
    return re.sub(r"^\[[^\]]*\]\s*", "", t, count=1).strip()


def main():
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    keep_map = json.load(io.open(DATA / "book_dedup.json", encoding="utf-8"))["keep_map"]
    dropped = set(keep_map.keys())

    buckets = defaultdict(list)
    for i, m in enumerate(meta):
        if m["book"] in dropped:
            continue
        b = body(texts[i], m)
        if len(b) >= MIN_LEN:
            buckets[b].append(i)

    inner = [(b, ids) for b, ids in buckets.items()
             if len(ids) > 1 and len({meta[i]["book"] for i in ids}) == 1]

    print("[inner] 组 %d，冗余块 %d" % (len(inner), sum(len(ids) - 1 for _, ids in inner)))

    size_dist = Counter(len(ids) for _, ids in inner)
    print("\n组大小分布:")
    for k in sorted(size_dist)[:8]:
        print("  %d 块组: %6d 组  (冗余 %d)" % (k, size_dist[k], (k - 1) * size_dist[k]))
    print("  >=9 块组: %d 组 (冗余 %d)"
          % (sum(v for k, v in size_dist.items() if k >= 9),
             sum((k - 1) * v for k, v in size_dist.items() if k >= 9)))

    len_by_size = defaultdict(list)
    for b, ids in inner:
        len_by_size[len(ids)].append(len(b))
    print("\n正文长度（字符，中位数）:")
    for k in sorted(len_by_size)[:6]:
        vals = sorted(len_by_size[k])
        print("  %d 块组: 中位 %d，最小 %d，最大 %d" % (k, vals[len(vals) // 2], vals[0], vals[-1]))

    # 高频短文本：同一本书里出现 >=3 次且 <=80 字的，最像页眉/水印
    short_hi = [(b, ids) for b, ids in inner if len(ids) >= 3 and len(b) <= 80]
    print("\n[高频短文本] 组 %d，冗余块 %d（占 inner 冗余 %.0f%%）"
          % (len(short_hi), sum(len(ids) - 1 for _, ids in short_hi),
             100.0 * sum(len(ids) - 1 for _, ids in short_hi) / max(1, sum(len(ids) - 1 for _, ids in inner))))
    print("样例：")
    for b, ids in sorted(short_hi, key=lambda x: -len(x[1]))[:10]:
        print("  %2d 块 | %-30s | %s" % (len(ids), meta[ids[0]]["book"][:30], b[:60].replace("\n", " ")))

    # 2 块组占多少
    two = [(b, ids) for b, ids in inner if len(ids) == 2]
    print("\n[2 块组] %d 组，%d 冗余块（%.0f%%）"
          % (len(two), len(two), 100.0 * len(two) / max(1, sum(len(ids) - 1 for _, ids in inner))))
    print("样例：")
    for b, ids in sorted(two, key=lambda x: -len(x[0]))[:8]:
        print("  %-32s | %s" % (meta[ids[0]]["book"][:32], b[:60].replace("\n", " ")))

    # 规则可行性：同书内"短且出现>=3次"的块，能覆盖多少；其中 md5 不同的（即规则扩展的新增）有多少
    # 这里只估一个上界：同书内长度<=80 的块，按前 20 字做 key，看重复情况
    short_key = defaultdict(lambda: defaultdict(list))
    for i, m in enumerate(meta):
        if m["book"] in dropped:
            continue
        b = body(texts[i], m)
        if 30 <= len(b) <= 80:
            short_key[m["book"]][b[:20]].append(i)
    rule = 0
    rule_groups = 0
    for book, keys in short_key.items():
        for k, ids in keys.items():
            if len(ids) >= 3:
                rule += len(ids) - 1
                rule_groups += 1
    print("\n[规则上界] 同书内 30–80 字、前 20 字相同的组 >=3 个成员：组 %d，可删上界 %d 块"
          % (rule_groups, rule))
    print("  （其中完全重复的已包含在 5,629 里，新增部分是 md5 不同但前 20 字相同的页眉类）")

    out = {"inner_groups": len(inner), "inner_redundant": sum(len(ids) - 1 for _, ids in inner),
           "size_dist": dict(size_dist), "short_hi_redundant": sum(len(ids) - 1 for _, ids in short_hi),
           "two_groups": len(two), "rule_groups": rule_groups, "rule_upper": rule}
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s" % OUT)


if __name__ == "__main__":
    main()
