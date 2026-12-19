import io

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()

i_app = txt.index("## 附录 A：五分钟答辩脚本")
i_ch = txt.index("## 十、完整代码档案")

A = txt[:i_app]            # 一 ~ 九章
B = txt[i_app:i_ch]        # 附录 A + 附录 B
C = txt[i_ch:]             # 第十章（含原结尾）

# 去掉 C 末尾的收尾标记，之后统一重建
end_marker = "---\n\n*报告完*"
i_end = C.rindex(end_marker)
C = C[:i_end]

body = A + C.rstrip("\n") + "\n\n---\n\n" + B.rstrip("\n.\n \t") + "\n\n---\n\n*报告完*\n"

# 清理可能出现的连续分隔线
while "\n---\n\n---\n" in body:
    body = body.replace("\n---\n\n---\n", "\n---\n")

io.open(P, "w", encoding="utf-8", newline="\n").write(body)

print("chars:", len(body), "lines:", body.count("\n") + 1)
for kw in ["## 九、参考资料", "## 十、完整代码档案", "## 附录 A", "## 附录 B", "*报告完*"]:
    print("%-22s -> %d" % (kw, body.find(kw)))
