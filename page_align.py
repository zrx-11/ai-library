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

5. 页级配不上但段落大片重合的（同一页被改写），退到段落级再认一次，
   标 rewrite——这类页整页 Jaccard 很低，段落却有一半以上原样保留。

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
PTHR = 0.8         # 段落级：两个段落算「同一段」
PMIN = 3           # 段落级回退至少命中这么多段
CACHE_V = 2


def _grams(text, n=4):
    t = re.sub(r"\s+", "", text or "")
    if not t:
        return frozenset()
    if len(t) <= n:
        return frozenset([t])
    return frozenset(t[i:i + n] for i in range(len(t) - n + 1))


def _para_grams(text):
    """按行切段（PDF 抽出来基本一行一段），只留够长的。"""
    out = []
    # 只按换行切。早先写成 `\n\s*\n|\n`，`\s*` 能吞换行，跟后面的 `\n`
    # 撞在一起，长页上回溯爆炸——两本书要 14 秒，DP 才 0.12 秒。
    for x in (text or "").split("\n"):
        x = "".join(x.split())
        if len(x) >= 24:          # 太短的多半是页眉、行号
            out.append(_grams(x))
    return out


def _pages(path):
    """逐页 (整页 4-gram, [段落 4-gram])；页码 0 起。"""
    import pymupdf as fitz
    doc = fitz.open(path)
    try:
        grams, paras = [], []
        for pg in doc:
            t = pg.get_text()
            grams.append(_grams(t))
            paras.append(_para_grams(t))
        return grams, paras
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
            pairs.append((i - 1, j - 1, round(s, 3), "page"))
            i -= 1
            j -= 1
        elif dp[i - 1][j] >= dp[i][j - 1]:
            i -= 1
        else:
            j -= 1
    pairs.reverse()
    return pairs


def _rescue_missing(pairs, ga, gb, para_a, para_b, n, m):
    """页级没配上的，退到段落级：整页改写时段落常常还留着大半。

    三个约束，防止把两页不相干的页硬凑成一对：
      - 候选页的整页相似度不能太低（>= 0.2），排除完全不同的内容；
      - 一页只能被认领一次；
      - 搜索范围限制在前锚点之后 4 页内。
    """
    got = set(i for i, _, _, _ in pairs)
    used = set(j for _, j, _, _ in pairs)      # 一页只能被认领一次
    out = list(pairs)
    for i in range(n):
        if i in got or not para_a[i]:
            continue
        lo, hi = 0, m - 1
        for a, b, _, _ in pairs:
            if a < i:
                lo = max(lo, b + 1)
            elif a > i:
                hi = min(hi, b - 1)
        hi = min(hi, lo + 3)
        if lo > hi:
            continue
        scored = []
        for j in range(lo, hi + 1):
            if j in used or _jac(ga[i], gb[j]) < 0.2:
                continue
            hits = sum(1 for x in para_a[i]
                       if any(_jac(x, y) >= PTHR for y in para_b[j]))
            scored.append((hits, j))
        if not scored:
            continue
        scored.sort(reverse=True)
        best = scored[0]
        second = scored[1] if len(scored) > 1 else (0, -1)
        if best[0] >= PMIN and best[0] > second[0] + 1:
            out.append((i, best[1], 0.0, "para"))
            used.add(best[1])
    out.sort()
    return out


def align(path_a, path_b, use_cache=True):
    """把 A 的页对到 B 的页上。"""
    if use_cache:
        cf = _cache_file(path_a, path_b)
        try:
            with open(cf, "r", encoding="utf-8") as f:
                got = json.load(f)
            if (got.get("v") == CACHE_V
                    and got.get("stamp_a") == _stamp(path_a)
                    and got.get("stamp_b") == _stamp(path_b)):
                return got
        except (OSError, ValueError):
            pass

    ga, para_a = _pages(path_a)
    gb, para_b = _pages(path_b)
    textless = all(not g for g in ga) or all(not g for g in gb)
    pairs = [] if textless else _align_seq(ga, gb)
    if pairs:
        pairs = _rescue_missing(pairs, ga, gb, para_a, para_b, len(ga), len(gb))

    offsets = [j - i for i, j, _, _ in pairs]
    hint = 0
    if offsets:
        offsets.sort()
        hint = offsets[len(offsets) // 2]

    out = {
        "v": CACHE_V,
        "n_a": len(ga), "n_b": len(gb),
        "matched": len(pairs),
        "coverage": round(len(pairs) / max(1, min(len(ga), len(gb))), 4),
        "pairs": [[i, j, s, k] for i, j, s, k in pairs],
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

    for item in al["pairs"]:
        i, j, s = item[0], item[1], item[2]
        kind = item[3] if len(item) > 3 else "page"
        if i == p:
            if kind == "para":
                return (min(n_b, j + 1), "rewrite")
            return (min(n_b, j + 1), "exact" if s >= EXACT else "close")

    prev = None
    nxt = None
    for item in al["pairs"]:
        i, j = item[0], item[1]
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