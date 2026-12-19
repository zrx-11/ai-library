import io, re

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()

pat = re.compile(r"\*\*\`([A-Za-z_][A-Za-z0-9_]*\(\))\`（(\d+)–(\d+)）\*\*")
n1 = len(pat.findall(txt))
txt2 = pat.sub(r"**`\1`（第 \2 行起）**", txt)

old2 = "**`_ensure()` / `ocr_available()`（13–42）**"
new2 = "**`_ensure()` / `ocr_available()`（第 13 行起）**"
n2 = txt2.count(old2)
txt2 = txt2.replace(old2, new2)

io.open(P, "w", encoding="utf-8", newline="\n").write(txt2)
print("single-func fixes:", n1)
print("double-func fixes:", n2)
print("residual range-style:", len(re.findall(r"\`（\d+–\d+）\*\*", txt2)))
print("chars:", len(txt2), "lines:", txt2.count("\n") + 1)
