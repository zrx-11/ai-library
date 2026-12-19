"""补充统计：短书、误判、字面核对的损失和随机顺序敏感性。仅需标准库。"""
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import provenance as p


def run():
    train, test, _, _ = p.prepare()
    record = p.classroom_experiment()
    matrix = record['record']['metrics']['logistic']['confusion_matrix']
    windows = [c for c in record['cases'] if c['size'] == p.WINDOW]
    counts = Counter(y for y, _ in train)
    books = {}
    for j, name in enumerate(p.BOOKS):
        row = matrix[j]
        predicted = sum(r[j] for r in matrix)
        total, tp = sum(row), row[j]
        books[name] = dict(characters=len(p.mask(p.corpus()[name].body)),
                           train=counts[j], test=total, predicted=predicted, hit=tp,
                           top3=sum(c['truth']==name and name in c['top'] for c in windows),
                           precision=tp/predicted if predicted else 0, recall=tp/total,
                           f1=2*tp/(total+predicted))
    # 先判断能否在未遮题名的正文中连起来，再检查原文件区间。
    # 未找到只能归到相应的处理阶段，不直接推定每一处失败的成因。
    lookup_audit = {}
    for size in (8,16,24,48):
        group = [c for c in record['cases'] if c['size']==size]
        reasons = Counter()
        for case in group:
            ref = p.corpus()[case['truth']]
            if case['found']:
                reasons['confirmed'] += 1
            elif case['query'] in ref.plain:
                reasons['not_contiguous_in_file'] += 1
            else:
                reasons['not_in_unmasked_body'] += 1
        lookup_audit[str(size)] = dict(reasons)
    # 只重复改变训练窗的打乱顺序，训练集合、词表与留出位置一概不动。
    old = p.SEED
    seeds = {}
    try:
        for seed in range(2024, 2029):
            p.SEED = seed
            idf, weights, _, _ = p.fit(train)
            ranks = [p.order(p.logits(weights, p.vector(s,idf))) for _,s in test]
            rep = p.report(ranks, test)
            seeds[seed] = {k:rep[k] for k in ('correct','top3_correct','macro_f1')}
            seeds[seed]['zero_hits'] = [name for j,name in enumerate(p.BOOKS)
                                         if not rep['confusion_matrix'][j][j]]
    finally:
        p.SEED = old
    assert len(windows)==len(test)
    return dict(books=books, matrix=matrix, literal=lookup_audit,
                seeds=seeds, paired=record['paired'],
                gained=[c['number'] for c in windows if c['single']!=c['truth']==c['top'][0]],
                lost=[c['number'] for c in windows if c['single']==c['truth']!=c['top'][0]])


if __name__ == '__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2))
