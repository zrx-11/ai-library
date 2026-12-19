import io, re, collections

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()
lines = txt.split("\n")

# 代码块掩码：fenced 内部不算
in_code = False
masked = []
for ln in lines:
    if ln.startswith("```"):
        in_code = not in_code
        masked.append("")
        continue
    masked.append("" if in_code else ln)

prose = "\n".join(masked)


def count(pat):
    return len(re.findall(pat, prose))


items = [
    ("破折号 ——", r"——"),
    ("翻案腔 不是..而是", r"不是[^。；\n]{0,40}(?:而是|，是)"),
    ("翻案腔 并非/不在于/看似/与其说", r"并非[^。\n]{0,30}而是|不在于[^。\n]{0,20}而在于|看似[^。\n]{0,20}实则|与其说[^。\n]{0,20}不如说"),
    ("提示语冒号 核心是/关键在于/一句话总结/原因", r"(一句话总结|核心是|关键在于|原因是|本质上是|换句话说|说白了|先说结论)\s*："),
    ("禁用起手式", r"说白了|说穿了|先说结论"),
    ("句首连接词 然而/因此/此外/与此同时/换言之", r"^\s*(然而|因此|此外|与此同时|换言之|总而言之)，?"),
    ("这意味着/这说明 复述", r"这意味着|这表明|这说明"),
    ("值得注意的是", r"值得注意的是"),
    ("拟人喻体 像一位/像一个+职业", r"(像|相当于)(一|一位|一个)(智慧的|聪明的|全能的|永不疲倦|贴身的)?(导师|秘书|助手|顾问|管家|审查员|实习生|老师)"),
    ("评委/答辩/打分/价值高 类", r"评委|答辩|打分|分数|拿分|得分|价值高|重点讲|重点展开|最能体现"),
    ("我/我的", r"我(的)?[^\s]"),
]

print("== AI 痕迹与话术密度 ==")
for name, pat in items:
    n = count(pat)
    print("%-34s %4d  (%.2f/千字)" % (name, n, n / (len(prose) / 1000.0)))

print("\n== 评委/答辩话术所在上下文（前 60 字） ==")
for i, ln in enumerate(masked):
    if re.search(r"评委|打分|分数|拿分|得分|价值高|重点讲|重点展开|最能体现|答辩", ln):
        print("%5d  %s" % (i + 1, ln.strip()[:100]))

print("\n== 疑似自我介绍/能力背景 ==")
for i, ln in enumerate(masked):
    if re.search(r"(我是|我的专业|我的背景|作为一名|本人|我的编程|我的经验|我不懂|我没有系统学过)", ln):
        print("%5d  %s" % (i + 1, ln.strip()[:100]))
