import io

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
lines = io.open(P, encoding="utf-8").read().split("\n")

for n in [42, 46, 130, 307, 415, 515, 594, 736, 773, 828, 853, 907, 975, 983, 1234, 1907, 3423, 4023, 4243, 4256, 4275]:
    print("---- %d" % n)
    print(lines[n - 1].strip())
