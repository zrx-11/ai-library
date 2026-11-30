"""构造三类型评测 query：书名型、章节型、内容型。"""
import json
import random
import re
from collections import defaultdict

import jieba

from . import config

BOOK_NOISE = re.compile(r"第\d+版|套装|全集|全\d+册|共\d+册|\d{3,}")
CJK = re.compile(r"[\u4e00-\u9fff]")


def clean_book(name):
    base = name.split("-")[0].strip()
    base = BOOK_NOISE.sub("", base)
    base = re.sub(r"[（(].*?[)）]", "", base)
    return base.strip(" _")[:24]


BLOCK = ["毛泽东", "习近平", "马克思主义", "共产党", "社会主义", "邓小平", "江泽民", "胡锦涛", "政治经济学"]


def build(n_per=30, seed=2026):
    rng = random.Random(seed)
    chunks = [json.loads(l) for l in open(config.CHUNKS, encoding="utf-8")]

    by_book = defaultdict(list)
    by_chapter = defaultdict(list)
    for i, c in enumerate(chunks):
        by_book[c["book"]].append(i)
        by_chapter[(c["book"], c["chapter"])].append(i)

    # 书名型
    books = [b for b, ids in by_book.items()
             if len(ids) >= 5 and len(clean_book(b)) >= 4
             and not any(k in b for k in BLOCK)]
    rng.shuffle(books)
    book_q = []
    for b in books[:n_per]:
        book_q.append({"q": clean_book(b), "type": "book", "gold_books": [b], "gold_chunks": []})

    # 章节型：取形如“第X章 …”的章节
    chapters = [(k, ids) for k, ids in by_chapter.items()
                if re.match(r"^第[一二三四五六七八九十百零〇\d]{1,4}[章节篇]", k[1]) and len(ids) >= 3]
    rng.shuffle(chapters)
    chap_q = []
    for (book, chap), ids in chapters[:n_per]:
        chap_q.append({
            "q": f"{clean_book(book)} {chap}"[:40],
            "type": "chapter",
            "gold_books": [book],
            "gold_chunks": ids[:50],
        })

    # 内容型：从块里抽关键词组 query
    pool = [i for i, c in enumerate(chunks) if len(CJK.findall(c["text"])) > 200]
    rng.shuffle(pool)
    content_q = []
    for i in pool[:n_per]:
        c = chunks[i]
        words = [w for w in jieba.cut(c["text"][:400]) if len(w) >= 2 and CJK.match(w)]
        seen = []
        for w in words:
            if w not in seen:
                seen.append(w)
        if len(seen) < 6:
            continue
        q = "".join(seen[:10])
        content_q.append({
            "q": q, "type": "content",
            "gold_books": [c["book"]],
            "gold_chunks": [i],
        })

    rows = book_q + chap_q + content_q
    out = config.CORPUS / "eval_queries.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("book", len(book_q), "chapter", len(chap_q), "content", len(content_q), "->", out)
    for r in rows[:3] + rows[30:33] + rows[60:63]:
        print(f"  [{r['type']}] {r['q'][:50]}")


if __name__ == "__main__":
    build()
