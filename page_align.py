"""page_align.py — 同名多版本 PDF 的页码互翻

库里同一本书可能有好几个修订版：44 页、45 页，或者页数相同但重排过的。
检索命中的块来自其中一份，用户手里打开的可能是另一份，页码按数字对过去
就会翻错页。

第一版用「每页正文的 sha1」做精确匹配，在真实数据上只配对到 66%——后段
整章改写时，每一页的文本都变了，哈希全部落空，只能按页序瞎猜。改成软
匹配：

1. 每页抽文本，切成 4-gram 集合，两页的相似度用 Jaccard。
2. 在对角线上做保序动态规划，最大化总相似度（相当于带权 LCS），允许
   中间插页、删页。
3. 配上的页给 exact（≥0.9）或 close（0.5–0.9）；配不上的用前后锚点
   线性插值，标 offset。
4. 图片型 PDF 没有文本层，退化成按页序平移并标 textless。

结果按文件 `size + mtime` 缓存在 `data/page_maps/`。
"""
import hashlib
import json
import os
import re

import paths

CACHE_DIR = paths.DATA_ROOT / "page_maps"
THR = 0.5          # 低于这个相似度认为不是同一页
EXACT = 0.9


def _grams(text, n=4):
    t = re.sub(r"\s+", "", text or "")
    if not t:
        return frozenset()
    if len(t) <= n:
        return frozenset([t])
    return frozenset(t[i:i + n] for i in range(len(t) - n + 1))


def _pages(path):
    """逐页 4-gram 集合；页码 0 起。"""
    import pymupdf as fitz
    doc = fitz.open(path)
    try:
        return [_grams(pg.get_text()) for pg in doc]
    finally:
        doc.close()


def _jac(a, b):
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if not inter:
        return 0.0
    return inter / float(len(a) + len(b) - inter)


def _stamp(path):
    st = os.stat(path)
    return "%d-%d" % (st.st_size, int(st.st_mtime))


def _cache_file(a, b):
    key = hashlib.md5(("%s|%s" % (_stamp(a), _stamp(b))).encode("utf-8")).hexdigest()[:16]
    return CACHE_DIR / ("%s.json" % key)


def _align_seq(ga, gb):
    """保序对齐：返回 [(i, j, sim), ...]，i/j 为 0 起页序。"""
    n, m = len(ga), len(gb)
    if n == 0 or m == 0:
        return []
    # 先算上三角的相似度，低于阈值的置 0，省得进 DP
    sim = [[0.0] * m for _ in range(n)]
    for i in range(n):
        li = len(ga[i])
        if not li:
            continue
        for j in range(m):
            lj = len(gb[j])
            if not lj:
                continue
            # 长度差三倍以上不可能像，跳过
            if li > lj * 3 or lj > li * 3:
                continue
            s = _jac(ga[i], gb[j])
            if s >= THR:
                sim[i][j] = s

    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        row, prev = dp[i], dp[i - 1]
        srow = sim[i - 1]
        for j in range(1, m + 1):
            best = row[j - 1] if row[j - 1] > prev[j] else prev[j]
            s = srow[j - 1]
            if s:
                cand = prev[j - 1] + s
                if cand > best:
                    best = cand
            row[j] = best

    pairs = []
    i, j = n, m
    while i > 0 and j > 0:
        s = sim[i - 1][j - 1]
        if s and abs(dp[i][j] - (dp[i - 1][j - 1] + s)) < 1e-9:
            pairs.append((i - 1, j - 1, round(s, 3)))
            i -= 1
            j -= 1
        elif dp[i - 1][j] >= dp[i][j - 1]:
            i -= 1
        else:
            j -= 1
    pairs.reverse()
    return pairs


def align(path_a, path_b, use_cache=True):
    """把 A 的页对到 B 的页上。"""
    if use_cache:
        cf = _cache_file(path_a, path_b)
        try:
            with open(cf, "r", encoding="utf-8") as f:
                got = json.load(f)
            if got.get("stamp_a") == _stamp(path_a) and got.get("stamp_b") == _stamp(path_b):
                return got
        except (OSError, ValueError):
            pass

    ga, gb = _pages(path_a), _pages(path_b)
    textless = all(not g for g in ga) or all(not g for g in gb)
    pairs = [] if textless else _align_seq(ga, gb)

    offsets = [j - i for i, j, _ in pairs]
    hint = 0
    if offsets:
        offsets.sort()
        hint = offsets[len(offsets) // 2]

    out = {
        "n_a": len(ga), "n_b": len(gb),
        "matched": len(pairs),
        "coverage": round(len(pairs) / max(1, min(len(ga), len(gb))), 4),
        "pairs": [[i, j, s] for i, j, s in pairs],
        "textless": bool(textless),
        "offset_hint": hint,
        "stamp_a": _stamp(path_a),
        "stamp_b": _stamp(path_b),
    }
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with open(_cache_file(path_a, path_b), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
    except OSError:
        pass
    return out


def map_page(page, al):
    """把 A 的第 page 页（1 起）翻到 B 的页码，返回 (页码, 置信度)。"""
    n_a, n_b = max(1, al["n_a"]), max(1, al["n_b"])
    p = min(max(int(page) - 1, 0), n_a - 1)

    for i, j, s in al["pairs"]:
        if i == p:
            return (min(n_b, j + 1), "exact" if s >= EXACT else "close")

    prev = None
    nxt = None
    for i, j, _ in al["pairs"]:
        if i < p:
            prev = (i, j)
        elif i > p and nxt is None:
            nxt = (i, j)

    if prev and nxt:
        span_a = max(1, nxt[0] - prev[0])
        est = prev[1] + round((p - prev[0]) * (nxt[1] - prev[1]) / span_a)
    elif prev:
        est = prev[1] + (p - prev[0])
    elif nxt:
        est = nxt[1] - (nxt[0] - p)
    else:
        est = p + al.get("offset_hint", 0)

    return (min(n_b, max(1, est + 1)), "offset")