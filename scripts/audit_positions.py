"""补充实验。只在每本书内移动连续留出区，重建词表，用五个位置检查结论的敏感性。
命令：python -S -B -X utf8 scripts/audit_positions.py
标准输出为 JSON。沿用主程序参数，不修改主模型、基准或用户数据。
"""
from collections import Counter
from pathlib import Path
import json
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import provenance as p


def blocks(fold):
    """划出 [lo, hi)，两侧各舍一窗。若留出区贴边，只舍存在的邻窗。"""
    train, test, bounds = [], [], {}
    for j, name in enumerate(p.BOOKS):
        text = p.mask(p.corpus()[name].body)
        size = p.WINDOW
        parts = [text[i:i+size] for i in range(0, len(text)-size+1, size)]
        n = len(parts)
        lo, hi = n * fold // 5, n * (fold + 1) // 5
        left = list(range(max(0, lo-1)))
        right = list(range(hi+1, n))
        tr = p.sample(left+right, p.TRAIN_CAP)
        te = p.sample(list(range(lo, hi)), p.TEST_CAP)
        assert all(i < lo-1 or i > hi for i in tr)
        train.extend((j, parts[i]) for i in tr)
        test.extend((j, parts[i]) for i in te)
        bounds[name] = [n, lo, hi]
    # 与主任务一致，先在训练集内去重，再去除测试中出现过的完整窗。
    seen = set()
    def distinct(rows):
        out = []
        for label, window in rows:
            if window not in seen:
                seen.add(window)
                out.append((label, window))
        return out
    a, b = distinct(train), distinct(test)
    assert not ({w for _, w in a} & {w for _, w in b})
    if fold == 4:
        assert (a, b) == p.prepare()[:2]
    return a, b, bounds


def evaluate(fold):
    train, test, bounds = blocks(fold)
    small, uni, _, _ = p.fit(train, unigrams_only=True)
    idf, weights, centroid, losses = p.fit(train)
    models = {}
    for name, vocab, model in (("centroid", idf, centroid), ("single", small, uni),
                               ("full", idf, weights)):
        xs = [p.vector(text, vocab) for _, text in test]
        assert all(xs), "本实验只有在每个测试窗都有训练词项时才使用常规评分"
        ranks = [p.order(p.logits(model, x)) for x in xs]
        report = p.report(ranks, test)
        models[name] = {k:report[k] for k in ("correct","accuracy","top3_correct","macro_f1")}
        models[name]["by_book"] = {
            title:[row[j],sum(row),sum(r[j] for r in report["confusion_matrix"])]
            for j,(title,row) in enumerate(zip(p.BOOKS,report["confusion_matrix"],strict=True))}
    return dict(position=fold+1, train=len(train), test=len(test), features=len(idf),
                bounds=bounds, models=models, final_online_loss=losses[-1])


def joint(record):
    """把同一测试窗按两个独立条件交叉计数。不能把并集叫作引用正确率。"""
    out = {}
    for row in record["record"]["length_study"]:
        size = row["characters"]
        counts = Counter()
        for c in record["cases"]:
            if c["size"] != size:
                continue
            inside = c["truth"] in c["top"]
            key = ("both" if inside else "literal_only") if c["found"] else (
                "rank_only" if inside else "neither")
            counts[key] += 1
        assert sum(counts.values()) == row["samples"]
        assert counts["both"] + counts["literal_only"] == row["source_found"]
        assert counts["both"] + counts["rank_only"] == row["top3"]
        out[size] = {key: counts[key] for key in ("both","rank_only","literal_only","neither")}
    return out


def worked_example():
    """重算第 076 窗中每个非零词项的统计、线性分与分差，供论文核查。"""
    train, test, _, _ = p.prepare()
    idf, weights, _, _ = p.fit(train)
    y, s = test[75]
    x = p.vector(s,idf)
    z = p.logits(weights,x)
    first = p.order(z)[0]
    counts = p.terms(s)
    norm = math.sqrt(sum(((1+math.log(counts[t]))*idf[t])**2 for t,_ in x))
    rows = []
    for t,v in x:
        df = sum(t in p.terms(w) for _,w in train)
        rows.append(dict(term=t,tf=counts[t],df=df,idf=idf[t],x=v,
                         w_first=weights[t][first],w_truth=weights[t][y],
                         delta=v*(weights[t][first]-weights[t][y])))
    assert abs(math.fsum(r["delta"] for r in rows) - z[first]+z[y]) < 1e-10
    return dict(text=s,truth=p.BOOKS[y],prediction=p.BOOKS[first],norm=norm,
                logits=dict(zip(p.BOOKS,z)),probabilities=dict(zip(p.BOOKS,p.softmax(z))),
                features=rows)


def run():
    record = p.classroom_experiment()
    positions = [evaluate(k) for k in range(5)]
    ref = record["record"]["metrics"]["logistic"]
    assert all(positions[-1]["models"]["full"][key] == ref[key]
               for key in ("correct", "accuracy", "top3_correct", "macro_f1"))
    return dict(positions=positions, joint=joint(record), example076=worked_example())


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
