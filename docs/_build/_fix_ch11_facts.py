import io, re

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()

pairs = [
    ("（`db.py` `items` 表，11 个字段）", "（`db.py` `items` 表，13 个字段）"),
    ("（`reader.html` 第 227 / 270 / 322 / 327 / 344 / 356 / 367 / 400 / 419 行十个分支）",
     "（`reader.html` 第 227、270、322、327、344、356、367、400、419 行共九个分支）"),
    ("只有 `app.py` 有跨模块出边**（8 条、136 次）",
     "只有 `app.py` 有跨模块出边**（7 条、合计 76 次，其中最重的是 `db.py` 39 次）"),
    ("只有 app.py 有跨模块出边（8 条、136 次）",
     "只有 app.py 有跨模块出边（7 条、合计 76 次）"),
]

for old, new in pairs:
    n = txt.count(old)
    if n == 0:
        print("MISS:", old[:50])
        continue
    txt = txt.replace(old, new)
    print("ok%-3d %s" % (n, old[:40]))

io.open(P, "w", encoding="utf-8", newline="\n").write(txt)
print("\nchars:", len(txt), "lines:", txt.count("\n") + 1)

# 结构自检
print("fences:", txt.count("\n```"))          # 应为偶数
print("h2:", len(re.findall(r"^## ", txt, re.M)))
print("h3:", len(re.findall(r"^### ", txt, re.M)))
for kw in ["## 十一、创新点", "11.5 边界", "## 附录 A", "## 附录 B"]:
    print("%-16s -> %d" % (kw, txt.find(kw)))
