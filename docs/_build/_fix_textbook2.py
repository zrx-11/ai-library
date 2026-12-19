import io, re

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()

pairs = [
    (r"\| 第 1 章.{0,4}AI 系统由数据、模型、工程共同构成.{0,4}的整体视角（理解框架） \|",
     "| 1.2 节「机器学习」（p.4）的整体视角（理解框架） |", "6.1 整体视角"),
    (r"\| 第 1 章 机器学习概述（数据准备：编码统一）；",
     "| 1.2.1 节「机器学习的定义」（p.5，以数据为前提）；", "6.1 六格式"),
    (r"\| 第 1 章 机器学习概述（数据准备与特征设计思路） \|",
     "| 1.2.1 节（p.5）与 1.6.1 节「环境准备」（p.15）（数据准备与特征设计思路） |", "6.1 链接"),
    (r"\| 第 4 章前馈神经网络（理解网络结构的基础）；第 1 章.{0,4}深度学习是表示学习.{0,4}（理解框架） \|",
     "| 4.1.1 节「基本概念」（p.116，理解网络结构）；1.3 节「深度学习」（p.8，表示学习） |", "6.1 OCR"),
    (r"\| 第 1 章 张量表示（直接使用）；第 3 章 k-means 的距离度量（直接使用）；第 2 章 线性回归的打分形式（形式借用，不训练） \|",
     "| 1.6.2 节「张量表示」（p.15，直接使用）；3.1.2 节「k-means 原理」（p.85，距离度量，直接使用）；2.1.2 节「线性回归」（p.34，打分形式，借用不训练） |",
     "6.1 Agent"),
]

for pat, rep, label in pairs:
    n = len(re.findall(pat, txt, re.S))
    if n == 0:
        print("MISS", label)
        continue
    txt = re.sub(pat, rep, txt, flags=re.S)
    print("ok%-3d %s" % (n, label))

io.open(P, "w", encoding="utf-8", newline="\n").write(txt)
print("\nchars:", len(txt), "lines:", txt.count("\n") + 1)
print("residual table rows:", len(re.findall(r"\| 第 [0-9] 章", txt)))
print("residual 教材第:", len(re.findall(r"教材第\s*[0-9一二三四五]\s*章", txt)))
