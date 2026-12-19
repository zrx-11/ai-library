import io, re

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()

fixes = [
    ("答辩现场任何模块出问题，都不会连带整个系统不可用。",
     "任何模块出问题，都不会连带整个系统不可用。"),

    ('最后这个 `meta` 字段是我特意设计的：**它把"检索"这一不可见的中间步骤变成了可见证据**。答辩演示时可以让评委直接看到"这个问题命中了《xx》第 3 条，相似度 0.71"，证明回答不是模型凭空生成。',
     '最后这个 `meta` 字段是我特意加的：**它把"检索"这个看不见的中间步骤变成可见证据**。前端会显示"这个问题命中了《xx》第 3 条，相似度 0.71"，看一眼就能判断回答是检索来的还是编的。'),

    ('报告 6.2 节专门标注了这一点，避免答辩时被追问"你这是不是线性回归"。',
     '报告 6.2 节专门标注了这一点，免得被误读成线性回归。'),

    ("自研轻量 RAG 链路（答辩出彩点，不依赖 LangChain/LlamaIndex/Dify）：",
     "自研轻量 RAG 链路，不依赖 LangChain/LlamaIndex/Dify："),

    ("**验证清单**（用于答辩前自查）：",
     "**启动前自查清单**："),
]

for old, new in fixes:
    n = txt.count(old)
    if n == 0:
        print("MISS:", old[:44])
        continue
    txt = txt.replace(old, new)
    print("ok%d  %s" % (n, old[:40]))

io.open(P, "w", encoding="utf-8", newline="\n").write(txt)

# ---- 列出剩余翻案腔与破折号，供逐条判断 ----
in_code = False
buf, masked = [], []
for ln in txt.split("\n"):
    if ln.startswith("```"):
        in_code = not in_code
        masked.append("")
        continue
    masked.append("" if in_code else ln)
prose = "\n".join(masked)

print("\n残留 评委:", txt.count("评委"), "答辩:", txt.count("答辩"), "（代码块内属正常）")

print("\n== 翻案腔候选 ==")
for i, ln in enumerate(masked):
    for m in re.finditer(r"不是[^。；\n]{0,40}(?:而是|，是)", ln):
        print("%5d | %s" % (i + 1, ln.strip()[:120]))
        break

print("\n== 破折号所在章节统计 ==")
sec = "封面"
cnt = {}
for ln in masked:
    if ln.startswith("## "):
        sec = ln[3:20]
    n = ln.count("——")
    if n:
        cnt[sec] = cnt.get(sec, 0) + n
for k, v in cnt.items():
    print("%-24s %d" % (k, v))
