import io, os, re

ROOT = r"C:\Users\<user>\Desktop\ai-library"
P = os.path.join(ROOT, "docs", "项目报告.md")
txt = io.open(P, encoding="utf-8").read()

pat = re.compile(
    r"> `([A-Za-z0-9_.]+)` 第 (\d+)\u2013(\d+) \u884c\uff08\u5168\u6587 (\d+) \u884c\uff09\n\n```[a-z]+\n(.*?)\n```\n",
    re.S,
)

ok = 0
bad = 0
for m in pat.finditer(txt):
    fn, a, b, total, body = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5)
    path = os.path.join(ROOT, fn) if fn.endswith(".py") else os.path.join(ROOT, "templates", fn)
    src = io.open(path, encoding="utf-8").read().splitlines()
    if len(src) != total:
        print("TOTAL MISMATCH %s: report %d vs file %d" % (fn, total, len(src)))
    seg = "\n".join(src[a - 1:b])
    if seg == body:
        ok += 1
        print("OK   %-13s %4d-%-4d lines=%d" % (fn, a, b, b - a + 1))
    else:
        bad += 1
        print("DIFF %-13s %4d-%-4d" % (fn, a, b))
        for i, (x, y) in enumerate(zip(seg.splitlines(), body.splitlines())):
            if x != y:
                print("   first diff at line %d:\n   src: %r\n   rep: %r" % (a + i, x, y))
                break

print("\nmatched blocks: %d, mismatched: %d" % (ok, bad))

# 结构检查
fences = txt.count("\n```")
print("fence lines:", fences, "even:", fences % 2 == 0)
print("total lines:", txt.count("\n") + 1, "chars:", len(txt))
print("h2 count:", len(re.findall(r"^## ", txt, re.M)))
