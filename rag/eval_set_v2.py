"""生成 v2 评测集：书 3 类 + 论文 2 类，gold 用全局 chunk id。"""
import json
import random
import re
from pathlib import Path

import jieba

DATA = Path(__file__).resolve().parent.parent / "data" / "corpus"
OUT = DATA / "eval_queries_v2.jsonl"
BOOK = DATA / "book_chunks_v2.jsonl"
PAPER = DATA / "paper_chunks.jsonl"

BLOCK = ("毛泽东", "习近平", "马克思主义", "共产党", "社会主义", "邓小平", "江泽民",
         "胡锦涛", "政治经济学", "党史")

rows = []
for f in (BOOK, PAPER):
    with open(f, encoding="utf-8") as fh:
        for line in fh:
            rows.append(json.loads(line))

print("chunks", len(rows))
rng = random.Random(2026)


def ok(s):
    return s and len(s) >= 3 and not any(b in s for b in BLOCK)


# 1 书名型
books = sorted({r["book"] for r in rows if r.get("type") == "book"})
books = [b for b in books if ok(b)]
title_q = []
for b in rng.sample(books, min(30, len(books))):
    title_q.append({"q": b, "type": "book", "gold_books": [b], "gold_chunks": []})

# 2 章节型
chap_idx = {}
for i, r in enumerate(rows):
    if r.get("type") == "book" and r.get("chapter") and len(r["chapter"]) >= 4:
        chap_idx.setdefault((r["book"], r["chapter"]), []).append(i)
keys = [k for k in chap_idx if ok(k[0])]
chap_q = []
for b, c in rng.sample(keys, min(30, len(keys))):
    chap_q.append({"q": f"{b} {c}", "type": "chapter", "gold_books": [b],
                   "gold_chunks": chap_idx[(b, c)][:50]})

# 3 内容型
book_ids = [i for i, r in enumerate(rows) if r.get("type") == "book"]
content_q = []
for i in rng.sample(book_ids, min(300, len(book_ids))):
    txt = rows[i]["text"].split("\n")[-1]
    words = [w for w in jieba.lcut(txt) if len(w) >= 2 and re.match(r"[\u4e00-\u9fff]", w)]
    words = list(dict.fromkeys(words))[:10]
    if len(words) < 5:
        continue
    content_q.append({"q": " ".join(words), "type": "content",
                      "gold_books": [rows[i]["book"]], "gold_chunks": [i]})
    if len(content_q) >= 30:
        break

# 4 论文标题型
paper_idx = {}
for i, r in enumerate(rows):
    if r.get("type") == "paper":
        paper_idx.setdefault(r["title"], []).append(i)
titles = [t for t in paper_idx if len(t) >= 8]
paper_title_q = []
for t in rng.sample(titles, min(20, len(titles))):
    paper_title_q.append({"q": t, "type": "paper_title", "gold_books": [t],
                          "gold_chunks": []})

# 5 论文主题型
paper_topic_q = []
abss = [i for i, r in enumerate(rows) if r.get("chunk_type") == "abstract"]
for i in rng.sample(abss, min(300, len(abss))):
    body = rows[i]["text"].split("\n")[-1]
    words = body.split()[:15]
    if len(words) < 8:
        continue
    paper_topic_q.append({"q": " ".join(words), "type": "paper_topic",
                          "gold_books": [rows[i]["title"]],
                          "gold_chunks": [i] + paper_idx[rows[i]["title"]][:6]})
    if len(paper_topic_q) >= 20:
        break

allq = title_q + chap_q + content_q + paper_title_q + paper_topic_q
with open(OUT, "w", encoding="utf-8") as fh:
    for q in allq:
        fh.write(json.dumps(q, ensure_ascii=False) + "\n")

from collections import Counter
print("total", len(allq), dict(Counter(q["type"] for q in allq)))
print("saved", OUT)
