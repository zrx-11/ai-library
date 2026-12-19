"""古籍出处识别。标准库实现的字符分类实验与独立的原文核对。"""
import argparse
import hashlib
import json
import math
import random
import re
import threading
from array import array
from bisect import bisect_right
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "classics"
BOOKS = tuple(sorted("三十六计 三国演义 三字经 世说新语 中庸 列子 千字文 唐诗三百首 大学 孟子 论语 诗经 道德经".split()))
CHINESE = re.compile(r"[\u3400-\u9fff\U00020000-\U0002ffff]")
NOTES = re.compile(r"\([^()\n]*\)|（[^（）\n]*）|【按语】")
TITLES = re.compile("|".join(sorted(BOOKS, key=len, reverse=True)))
WINDOW, TRAIN_CAP, TEST_CAP = 48, 72, 20
EPOCHS, RATE, SEED = 12, 1.0, 2026
LOCK = threading.Lock()


def normalize(s):
    return "".join(CHINESE.findall(s))


def body(raw):
    # 清除题头、章名与版本校注，保留正文换行，便于展示邻近原句。
    lines = (v.strip() for v in raw.splitlines())
    text = "\n".join(v for v in lines if v and not v.startswith(("#", "○", "〔")))
    return NOTES.sub("", text)


class TextIndex:
    """把检索串的每个汉字映射回随包 TXT 的原始位置，独立于分类词表。"""

    def __init__(self, raw):
        self.raw = raw
        self.starts = []
        self.positions = array("I")
        self.clean_lines = []
        self.body = body(raw)
        start = 0
        for row, line in enumerate(raw.splitlines(keepends=True), 1):
            self.starts.append(start)
            if line.strip() and not line.lstrip().startswith(("#", "○", "〔")):
                self.clean_lines.append(row)
                # 用等长空格遮住注释，保留字符在原文件中的位置。
                visible = NOTES.sub(lambda m: " " * len(m[0]), line)
                self.positions.extend(start + m.start() for m in CHINESE.finditer(visible))
            start += len(line)
        self.plain = "".join(map(raw.__getitem__, self.positions))

    def locate(self, q):
        """q 已去掉非汉字。保留原标点、换行及同书的重叠命中，行号从 1 开始。"""
        if not q:
            return
        pos = self.plain.find(q)
        while pos != -1:
            first = self.positions[pos]
            end = self.positions[pos + len(q) - 1] + 1
            quote = self.raw[first:end]
            # 清洗会让题头或校注两端的文字相邻，不能拼成一条引文。
            if normalize(quote) == q and not re.search(r"\n[ \t]*(?:#|○|〔)", quote):
                line = bisect_right(self.starts, first)
                last = bisect_right(self.starts, end - 1)
                left = max(first - 48, self.starts[line - 1])
                right = min(end + 48, self.starts[last] if last < len(self.starts) else len(self.raw))
                # 长行尽量停在句读处，只有确实截断时才加省略号。
                before, after = self.raw[left:first].lstrip(), self.raw[end:right].rstrip()
                if left > self.starts[line-1]:
                    boundaries = list(re.finditer(r"[。！？；]", before))
                    cut = next((m.end() for m in reversed(boundaries) if m.end() < len(before)-6), None)
                    before = before[cut:] if cut else "…" + before
                if right < (self.starts[last] if last < len(self.starts) else len(self.raw)):
                    stop = re.search(r"[。！？；][」』”）]?", after)
                    after = after[:stop.end()] if stop else after + "…"
                yield dict(line=line, end_line=last, quote=quote, before=before, after=after)
            pos = self.plain.find(q, pos + 1)


@lru_cache(maxsize=1)
def corpus():
    # 训练和核对共用同一份文件快照，证据索引不参与分类或特征选择。
    return {title: TextIndex((ROOT / "books" / (title + ".txt")).read_text(encoding="utf-8-sig"))
            for title in BOOKS}


def lookup(q):
    """查遍全部随包书目，保留每本命中书的所有位置。"""
    return {name: hits for name, index in corpus().items() if (hits := list(index.locate(q)))}


def mask(s):
    # 训练与推理使用同一份固定书名表，避免把“孟子”等题名当成标签。
    return TITLES.sub("", normalize(s))


def sample(values, cap):
    if len(values) <= cap:
        return values
    return [values[i * (len(values) - 1) // (cap - 1)] for i in range(cap)]


def prepare():
    raw, hashes, train, test = {}, {}, [], []
    for i, title in enumerate(BOOKS):
        book = corpus()[title]
        hashes[title] = hashlib.sha256(book.raw.encode()).hexdigest()
        raw[title] = book.body
        clean = mask(raw[title])
        parts = [clean[j:j+WINDOW] for j in range(0, len(clean)-WINDOW+1, WINDOW)]
        boundary = len(parts) * 4 // 5
        # 每本书尾部独立评估。跳过边界窗口，使相邻上下文不跨集合。
        train.extend((i,x) for x in sample(parts[:boundary-1], TRAIN_CAP))
        test.extend((i,x) for x in sample(parts[boundary:], TEST_CAP))

    seen = set()
    def unique(rows):
        for i,x in rows:
            if x not in seen:
                seen.add(x)
                yield i,x
    train = list(unique(train))
    test = list(unique(test))
    return train, test, raw, hashes


def terms(s):
    return Counter(list(s) + [s[i:i+2] for i in range(len(s)-1)])


def vector(s, idf):
    counts = terms(s)
    features = [(t,(1+math.log(n))*idf[t]) for t,n in counts.items() if t in idf]
    norm = math.sqrt(sum(x*x for _,x in features))
    return [(t, v/norm) for t,v in features]


def logits(weights, x):
    result = [0.0] * len(BOOKS)
    for t,v in x:
        for j,w in enumerate(weights[t]):
            result[j] += v*w
    return result


def softmax(z):
    peak = max(z)
    e = [math.exp(v-peak) for v in z]
    total = sum(e)
    return [v/total for v in e]


def order(values):
    return sorted(range(len(values)), key=values.__getitem__, reverse=True)


def score_difference(x, weights, first, other):
    """分解 softmax 之前的原始分差。各项相加等于两个类别的得分差。"""
    values = sorted(((v * (weights[t][first] - weights[t][other]), t)
                     for t, v in x), reverse=True)
    positive = [(k, t) for k, t in values if k > 0][:3]
    negative = [(k, t) for k, t in reversed(values) if k < 0][:3]
    gap = math.fsum(k for k, _ in values)
    shown = positive + negative
    return dict(first=BOOKS[first], other=BOOKS[other], gap=round(gap, 8),
                terms=[dict(term=t, value=round(k, 8)) for k, t in shown],
                rest=round(gap - math.fsum(k for k, _ in shown), 8))


def fit(train, *, unigrams_only=False):
    # 文档频率仅遍历训练窗，去掉仅出现一次的词，避免在大量低频词上过拟合。
    df = Counter()
    for _,s in train:
        df.update(terms(s).keys())
    # 消融对照只改变词表。向量归一化、训练样本、打乱顺序与学习率保持相同。
    idf = {t:1+math.log((1+len(train))/(1+n)) for t,n in df.items()
           if n >= 2 and (not unigrams_only or len(t) == 1)}
    xs = [(y,vector(s,idf)) for y,s in train]
    centers = {t:[0.0]*len(BOOKS) for t in idf}
    for y,x in xs:
        for t,v in x:
            centers[t][y] += v
    norms = [math.sqrt(sum(v[j]**2 for v in centers.values())) for j in range(len(BOOKS))]
    for weights in centers.values():
        for j,norm in enumerate(norms):
            weights[j] /= norm or 1

    # 无截距 softmax 回归；交叉熵关于 W 的梯度为 x (p - one_hot(y))^T。
    w = {t:[0.0]*len(BOOKS) for t in idf}
    rng = random.Random(SEED)
    losses = []
    for epoch in range(EPOCHS):
        rng.shuffle(xs)
        loss = 0.0
        eta = RATE / math.sqrt(1+epoch/4)
        for y,x in xs:
            prob = softmax(logits(w,x))
            loss -= math.log(prob[y])
            step = [eta*((j==y)-p) for j,p in enumerate(prob)]
            for t,v in x:
                weights = w[t]
                for j,a in enumerate(step):
                    weights[j] += a*v
        losses.append(round(loss/len(xs),6))
    return idf, w, centers, losses


def report(ranks, test):
    matrix = [[0]*len(BOOKS) for _ in BOOKS]
    hits, failures = 0, []
    for rank,(y,s) in zip(ranks,test,strict=True):
        matrix[y][rank[0]] += 1
        hits += y in rank[:3]
        if rank[0] != y:
            failures.append(dict(text=s,truth=BOOKS[y],predicted=BOOKS[rank[0]]))
    scores = []
    for j,row in enumerate(matrix):
        pred_n = sum(line[j] for line in matrix)
        scores.append(2*row[j]/max(1,sum(row)+pred_n))
    correct = sum(row[j] for j,row in enumerate(matrix))
    return dict(accuracy=round(correct/len(test),6), correct=correct,
                macro_f1=round(sum(scores)/len(scores),6),top3=round(hits/len(test),6),
                top3_correct=hits,confusion_matrix=matrix,errors=failures)


def _compute(cases=None):
    train,test,_,hashes = prepare()
    idf,w,centers,losses = fit(train)
    counts = Counter(y for y,_ in train)
    prior = order([counts[j] for j in range(len(BOOKS))])
    vectors = [vector(s,idf) for _,s in test]
    metrics = {"majority":report([prior]*len(test),test)}
    for name,weights in (("centroid",centers),("logistic",w)):
        metrics[name] = report([order(logits(weights,x)) for x in vectors],test)
    record = dict(labels=BOOKS, train_size=len(train), test_size=len(test),
                  train_per_book={BOOKS[j]:n for j,n in counts.items()},
                  test_per_book=dict(Counter(BOOKS[y] for y,_ in test)),
                  parameters=dict(window=WINDOW, train_cap=TRAIN_CAP, test_cap=TEST_CAP,
                                  seed=SEED,epochs=EPOCHS,learning_rate=RATE,min_df=2),
                  features=len(idf),sha256=hashes,online_loss=losses,metrics=metrics,
                  length_study=length_study(test, idf, w, cases))
    return record, idf, w, train, test


@lru_cache(maxsize=1)
def _experiment():
    # 日常辨源只保留主模型，不保存逐窗轨迹或运行额外对照。
    return _compute()[:3]


def experiment():
    with LOCK:
        return _experiment()[0]


def similar_line(index, tokens):
    """相似行只作比对提示。返回实际文件中的一段连续文字及行号。"""
    best, excerpt, row = 0, "", 0
    for n, line in zip(index.clean_lines, index.body.split("\n")):
        clean = normalize(line)
        score = sum(clean[i:i+2] in tokens for i in range(len(clean)-1))
        if score <= best:
            continue
        start = index.starts[n-1]
        raw = index.raw[start:index.starts[n] if n < len(index.starts) else None].strip()
        offsets = [m.start() for m in CHINESE.finditer(raw)]
        visible = normalize(raw)
        anchor = next((offsets[i] for i in range(len(visible)-1)
                       if visible[i:i+2] in tokens), None)
        if anchor is not None:
            left = max(0, anchor - 48)
            best, excerpt, row = score, raw[left:left+180], n
    return excerpt, row


def length_study(test, idf, weights, cases=None):
    """只截短同一批测试窗，不再训练。查原文的覆盖数始终独立于模型指标。"""
    result = []
    for size in (8, 16, 24, WINDOW):
        top1 = top3 = found = outside = shared = multiline = 0
        for number, (y, text) in enumerate(test, 1):
            query = text[:size]
            x = vector(query, idf)
            ranks = order(logits(weights, x))[:3] if x else []
            top1 += ranks[:1] == [y]
            top3 += y in ranks
            hits = lookup(query)
            if cases is not None:
                # 同一编号固定同一个测试窗，便于对照加长输入前后的变化。
                # 排名固定后再用标签选对照书，标签不进入特征。
                detail = None
                if ranks:
                    other = y if y != ranks[0] else ranks[1]
                    detail = score_difference(x, weights, ranks[0], other)
                cases.append(dict(number=number, size=size, truth=BOOKS[y], query=query,
                                  top=[BOOKS[j] for j in ranks], found=BOOKS[y] in hits,
                                  difference=detail))
            if BOOKS[y] in hits:
                found += 1
                outside += y not in ranks
                shared += len(hits) > 1
                multiline += all(h["line"] != h["end_line"] for h in hits[BOOKS[y]])
        result.append(dict(characters=size, samples=len(test), top1=top1, top3=top3,
                           source_found=found, source_outside_top3=outside,
                           shared=shared, only_multiline=multiline))
    return result


def classroom_experiment():
    """独立重训两套词表并进行配对比较。只读取进程内同一份古籍快照。"""
    cases = []
    record, _, _, train, test = _compute(cases)
    idf, weights, _, _ = fit(train, unigrams_only=True)
    ranks = [order(logits(weights, vector(text, idf))) for _, text in test]
    single = report(ranks, test)
    # 对同一个窗比较两种模型预测，单独保留改善与退步，避免净差掩盖变化。
    paired = Counter()
    full = (c for c in cases if c["size"] == WINDOW)
    for c, rank in zip(full, ranks, strict=True):
        c["single"] = BOOKS[rank[0]]
        before = c["single"] == c["truth"]
        after = c["top"][:1] == [c["truth"]]
        paired[{(True, True): "both", (True, False): "lost",
                (False, True): "gained", (False, False): "neither"}[before, after]] += 1
    return dict(record=record, unigram=dict(features=len(idf), metrics=single),
                paired={k: paired[k] for k in ("gained", "lost", "both", "neither")},
                cases=cases)


def predict(text):
    """返回模型概率排序。exact_books 独立报告全文逐字匹配，不影响模型得分。"""
    if not isinstance(text,str) or len(text)>2000:
        raise ValueError("请提供不超过 2000 个字符的摘录")
    q = normalize(text)
    if len(q)<4:
        raise ValueError("请至少输入 4 个汉字")
    with LOCK:
        record,idf,w = _experiment()
    v = vector(mask(text),idf)
    probs = softmax(logits(w,v))
    hits = lookup(q)
    tokens = {q[j:j+2] for j in range(len(q)-1)}
    result = []
    top = order(probs)[:3] if v else []
    for j in top:
        title = BOOKS[j]
        if title in hits:
            first = hits[title][0]
            excerpt, line = first["quote"], first["line"]
        else:
            excerpt, line = similar_line(corpus()[title], tokens)
        result.append(dict(book=title,score=round(probs[j],6),excerpt=excerpt,
                           line=line,exact=title in hits))
    return dict(candidates=result, exact_books=list(hits), matches=hits, characters=len(q),
                difference=score_difference(v, w, top[0], top[1]) if top else None,
                length_study=record["length_study"],
                warning="缺乏有效特征" if not v else
                "短句预测不稳定，请核对原文" if len(q)<18 else
                "仅在 13 本古籍中推断，库外文本也可能返回候选")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,help="输出 UTF-8 JSON 实验记录")
    parser.add_argument("--query",help="同时演示摘录识别")
    args = parser.parse_args()
    result = experiment()
    if args.output:
        if args.output.resolve() in [Path(__file__).resolve(), ROOT/"metrics.json", *(ROOT/"books").glob("*.txt")]:
            parser.error("请另选输出路径，避免覆盖源码、文本或基准记录")
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
    print("train",result["train_size"],"test",result["test_size"],"features",result["features"])
    for name,m in result["metrics"].items():
        print(name,"accuracy",m["accuracy"],"macro_f1",m["macro_f1"],"top3",m["top3"])
    if args.query:
        print(json.dumps(predict(args.query),ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
