import io

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()

bad = "自研轻量 RAG 链路，不依赖 LangChain/LlamaIndex/Dify："
good = "自研轻量 RAG 链路（答辩出彩点，不依赖 LangChain/LlamaIndex/Dify）："

n = txt.count(bad)
print("found:", n)
txt = txt.replace(bad, good)
io.open(P, "w", encoding="utf-8", newline="\n").write(txt)
print("restored")
