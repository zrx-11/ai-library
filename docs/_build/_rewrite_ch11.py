import io, re

DOCS = r"C:\Users\<user>\Desktop\ai-library\docs"
P = DOCS + r"\项目报告.md"
txt = io.open(P, encoding="utf-8").read()
new = io.open(DOCS + r"\_build\_ch11.md", encoding="utf-8").read().strip()

start = txt.index("## 十一、创新点")
end = txt.index("## 附录 B：复现与验证命令")
old_len = end - start
txt = txt[:start] + new + "\n\n" + txt[end:]

# 散落的话术：逐条换客观表述
fixes = [
    ('本报告有一个贯穿全文的标注体系，用于区分"哪部分是我做的、哪部分是课程所学、哪部分由开源提供"。答辩时可以直接按标签定位内容。',
     '本报告有一个贯穿全文的标注体系，用来区分哪部分是我做的、哪部分是课程所学、哪部分由开源提供。按标签可以直接定位到对应内容。'),

    ('这是本项目最重要的设计决策，也是答辩时必须讲清的一点：',
     '这个设计决定了后面所有模块能走多远：'),

    ('这是本项目面对"平台内容抓不到"这一客观现实做出的策略选择，也是答辩时最能体现工程判断力的部分。',
     '平台内容抓不到是客观现实，这个策略就是照着这个现实定下来的。'),

    ('最后这个 `meta` 字段是我特意设计的：**它把"检索"这一不可见的中间步骤变成了可见证据**。答辩演示时可以让评委直接看到"这个问题命中了《xx》第 3 条，相似度 0.71"，证明回答不是模型凭空编的。',
     '最后这个 `meta` 字段是我特意加的：**它把"检索"这个看不见的中间步骤变成可见证据**。前端会显示"这个问题命中了《xx》第 3 条，相似度 0.71"，看一眼就能判断回答是检索来的还是编的。'),

    ('这是全项目最接近课程内容的部分，也是答辩时最应该展开的部分。',
     '这是全项目里和课程内容贴得最近的一块。'),

    ('这一点在答辩时如果被问到，要能答清楚。',
     '这一点值得记住，不然容易被人当成配置错误。'),

    ('本章把九个模块的真实源码逐字收入，供答辩对照、也供后续维护。',
     '本章把九个模块的真实源码逐字收入，供对照，也供以后维护。'),
]

for old, newtxt in fixes:
    n = txt.count(old)
    if n == 0:
        print("MISS:", old[:46])
        continue
    txt = txt.replace(old, newtxt)
    print("ok%d  %s" % (n, old[:40]))

io.open(P, "w", encoding="utf-8", newline="\n").write(txt)
print("\nold ch11+appA chars:", old_len, "-> new:", len(new))
print("chars:", len(txt), "lines:", txt.count("\n") + 1)
print("residual 评委:", txt.count("评委"), " 答辩:", txt.count("答辩"))
