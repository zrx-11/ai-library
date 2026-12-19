import io

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()
old = "这个项目接住的是一个被开源工具忽略的问题。现有稍后读工具把"
new = "这个项目接住的是一个被开源生态忽略的问题。现有稍后读产品把"
assert txt.count(old) == 1
txt = txt.replace(old, new)
io.open(P, "w", encoding="utf-8", newline="\n").write(txt)
print("ok", len(txt))
