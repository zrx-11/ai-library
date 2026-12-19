import io, re

P = r"C:\Users\<user>\Desktop\ai-library\docs\项目报告.md"
txt = io.open(P, encoding="utf-8").read()

F = [
('这样标注就不是一张孤立图片，而是能检索、能问答的条目',
 '这样标注就成了一条能检索、能问答的条目，不再是一张孤立的图片'),

('第一至九章是讲解——来源、用途、架构、实现、算法、归属、踩坑、改进、参考；',
 '第一至九章是讲解，依次是来源、用途、架构、实现、算法、归属、踩坑、改进、参考；'),

('这四件事上的行为完全一致——都要出现在书架',
 '这四件事上的行为完全一致，都要出现在书架'),

('不会要求用户删库重建——数据是用户真实的 476 本书',
 '不会要求用户删库重建，数据是用户真实的 476 本书'),

('因此不存在"构造参数读任意文件"的风险——这是本地 Web 应用最容易被忽视的一点',
 '因此不存在"构造参数读任意文件"的风险。这一点在本地 Web 应用里最容易被忽视'),

('不上传任何服务器**——这是"本地优先"的实际含义。',
 '不上传任何服务器**，这是"本地优先"的实际含义。'),

('这条回退路径是必要的——签名接口会被风控',
 '这条回退路径是必要的，签名接口会被风控'),

('**不能把它 import 进来**——它的 transformers / torch 版本与书库的 pix2tex 冲突。',
 '**不能把它 import 进来**，它的 transformers / torch 版本与书库的 pix2tex 冲突。'),

('用预训练权重是唯一合理选择——这也是 1.4 节"不重复造轮子"策略的具体体现。',
 '用预训练权重是唯一合理选择，这也是 1.4 节"不重复造轮子"策略的具体体现。'),

('在公式识别上未必占优——它们擅长理解图像语义',
 '在公式识别上未必占优，它们擅长理解图像语义'),

('用户只能按页码翻——这是能力边界，不是 bug。',
 '用户只能按页码翻。这是能力边界，不算 bug。'),

('但那是**为了用而用**——既不提升项目质量',
 '但那是**为了用而用**，既不提升项目质量'),

('开发服务器就是正确选择——上 gunicorn 只会增加打包复杂度。',
 '开发服务器就是正确选择，上 gunicorn 只会增加打包复杂度。'),
]

for old, new in F:
    n = txt.count(old)
    if n == 0:
        print("MISS:", old[:48])
        continue
    txt = txt.replace(old, new)
    print("ok  %s" % old[:38])

io.open(P, "w", encoding="utf-8", newline="\n").write(txt)

in_code = False
masked = []
for ln in txt.split("\n"):
    if ln.startswith("```"):
        in_code = not in_code
        masked.append("")
        continue
    masked.append("" if in_code else ln)
prose = "\n".join(masked)

nch = len(prose)
print("\n破折号(正文): %d  (%.2f/千字)" % (prose.count("——"), prose.count("——") / (nch / 1000.0)))
print("翻案腔:", len(re.findall(r"不是[^。；\n]{0,40}(?:而是|，是)", prose)))
print("评委:", txt.count("评委"), "答辩:", txt.count("答辩"))
print("chars:", len(txt), "lines:", txt.count("\n") + 1)
