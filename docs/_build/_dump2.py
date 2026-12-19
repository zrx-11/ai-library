import io, re

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()
lines = txt.split("\n")

in_code = False
print("== 正文破折号 ==")
for i, ln in enumerate(lines):
    if ln.startswith("```"):
        in_code = not in_code
        continue
    if in_code or "——" not in ln:
        continue
    print("%5d | %s" % (i + 1, ln.strip()[:150]))

in_code = False
print("\n== 剩余翻案腔 ==")
for i, ln in enumerate(lines):
    if ln.startswith("```"):
        in_code = not in_code
        continue
    if in_code:
        continue
    if re.search(r"不是[^。；\n]{0,40}(?:而是|，是)", ln):
        print("%5d | %s" % (i + 1, ln.strip()[:150]))
