import io, os, shutil

DOCS = r"C:\Users\<user>\Desktop\ai-library\docs"
SRC = os.path.join(DOCS, "项目报告.md")
BAK_DIR = os.path.join(DOCS, "_backup")
BAK = os.path.join(BAK_DIR, "项目报告.v1.md")

old = io.open(SRC, encoding="utf-8").read()
chap = io.open(os.path.join(DOCS, "_chapter10.md"), encoding="utf-8").read()

if not os.path.isdir(BAK_DIR):
    os.makedirs(BAK_DIR)
shutil.copy2(SRC, BAK)

marker = "---\n\n*报告完*"
idx = old.rfind(marker)
if idx == -1:
    raise SystemExit("end marker not found")

head = old[:idx].rstrip("\n")
new = head + "\n" + chap.rstrip("\n") + "\n\n---\n\n*报告完*\n"

io.open(SRC, "w", encoding="utf-8", newline="\n").write(new)

print("backup :", BAK)
print("old    : %d chars / %d lines" % (len(old), old.count("\n") + 1))
print("chap10 : %d chars / %d lines" % (len(chap), chap.count("\n") + 1))
print("new    : %d chars / %d lines" % (len(new), new.count("\n") + 1))
print("h2 headings:", new.count("\n## "))
print("code fences:", new.count("\n```"))
