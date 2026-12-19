"""给 index_v2/meta.jsonl 补全书籍分类（cat 字段）。

按 catalog_v2.jsonl 的 path stem -> cat 映射回填；论文侧补 title -> arXiv 主分类。
原地重写前先备份 meta.jsonl.bak。
"""
import json
import re
import shutil
from pathlib import Path

IDX = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\data\index_v2")
META = IDX / "meta.jsonl"
CAT = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\data\corpus\catalog_v2.jsonl")
PCF = Path(r"D:\03-AI\codex\人工智能导论_大作业\ai-library\data\corpus\paper_chunks.jsonl")


def norm_stem(s):
    """与抽取脚本 book_name() 对齐：去尾部 -数字 后缀，截断 60 字符。"""
    s = re.sub(r"-\d{1,3}$", "", s)
    return s[:60]


stem2cat = {}
for line in open(CAT, encoding="utf-8"):
    r = json.loads(line)
    if r.get("type") == "book":
        stem2cat.setdefault(norm_stem(Path(r["path"]).stem), r.get("cat", ""))

title2cat = {}
for line in open(PCF, encoding="utf-8"):
    r = json.loads(line)
    if r.get("chunk_type") == "abstract":
        title2cat.setdefault(r.get("title", ""), r.get("cat", ""))

print(f"[map] books={len(stem2cat)} papers={len(title2cat)}", flush=True)

rows = []
filled = 0
for line in open(META, encoding="utf-8"):
    m = json.loads(line)
    if not m.get("cat"):
        if m.get("type") == "paper":
            c = title2cat.get(m.get("title", ""), "")
        else:
            c = stem2cat.get(m.get("book", ""), "")
        if c:
            m["cat"] = c
            filled += 1
    rows.append(m)

print(f"[fill] {filled}/{len(rows)}", flush=True)
if not (IDX / "meta.jsonl.bak").exists():
    shutil.copy2(META, IDX / "meta.jsonl.bak")

with open(META, "w", encoding="utf-8") as f:
    for m in rows:
        f.write(json.dumps(m, ensure_ascii=False) + "\n")
print("[done]", flush=True)
