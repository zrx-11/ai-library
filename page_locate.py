"""在 PDF 的某一页里找出某段文字落在哪，给高亮和聚焦用。

索引里的文字是抽取/OCR 得来的，和页面的文字层不一定逐字对得上——「机器学习实战」那页里
「朽此8\\10」这种就是 OCR 错字。所以不能整段直接搜，得由长到短退：先试 40 字，再 28、20、
14、10、8，最后 6 字。任一级命中就停。全都不中就退回按文本块找，取重合度最高的那块。
"""

import re

# 短于这个长度的片段太容易误命中别的地方，不再往下试
_MIN_LEN = 4


def _flat(s):
    """压成一行：换行、连续空格都收成一个空格，保留标点。"""
    return " ".join((s or "").split())


def _lines(text):
    out = []
    for l in (text or "").replace("\r", "").split("\n"):
        l = " ".join(l.split())
        if l:
            out.append(l)
    return out


def _cuts(text, wins=(34, 24, 16, 10, 7)):
    """候选片段。

    最早一版拿整段压缩后直接搜，结果跨页眉和正文的长串被拆成十几个词，框落在页眉上。
    改成按行走：跳过「114」这种页码行，从正文行里从长到短试；行都不够长再退回按句切。
    """
    lines = _lines(text)
    cands = []
    body = [l for l in lines if len(l) >= 10] or lines
    for ln in body[:2]:
        for n in wins:
            if len(ln) >= n:
                cands.append(ln[:n])
        if len(ln) >= _MIN_LEN:
            cands.append(ln)
    flat = " ".join(lines)
    for seg in re.split(r"[。！？；]", flat)[:3]:
        seg = seg.strip()
        if len(seg) >= 10:
            cands.extend([seg[:30], seg[:16]])
    seen, res = set(), []
    for c in cands:
        if len(c) >= _MIN_LEN and c not in seen:
            seen.add(c)
            res.append(c)
    return res


def _blocks_fallback(page, text):
    """按文本块找：拿每块的字做字符集合，重合率最高的那块算命中。"""
    import pymupdf as fitz
    want = set(_flat(text)[:200])
    if not want:
        return []
    best, best_score = None, 0.0
    for b in page.get_text("blocks") or []:
        chunk = set(_flat(b[4] if len(b) > 4 else ""))
        if not chunk:
            continue
        score = len(want & chunk) / float(len(want))
        if score > best_score:
            best_score, best = score, b
    if best and best_score >= 0.6:
        return [fitz.Rect(best[:4])]
    return []


def locate(page, text):
    """返回 (quads 列表, 实际命中的那段文字)。没命中就是 ([], '')。"""
    for cand in _cuts(text):
        try:
            qs = page.search_for(cand, quads=True)
        except Exception:
            qs = []
        if qs:
            return qs, cand
    rects = _blocks_fallback(page, text)
    if rects:
        return rects, ""
    return [], ""


def box_of(quads):
    """把若干 quad 合成一个外接矩形；空列表返回 None。"""
    import pymupdf as fitz
    box = None
    for q in quads:
        r = getattr(q, "rect", q)
        box = fitz.Rect(r) if box is None else (box | fitz.Rect(r))
    return box


def rows_for(page, start_box, text, max_rows=60):
    """从命中那一行往下数，凑够这段文字的行数，返回每行的矩形。

    只高亮命中片段本身，往往只盖住第一行半句，下面还是得自己找。按话长度往下补行，
    高亮才对得上「这一段」。
    """
    import pymupdf as fitz
    if start_box is None:
        return []
    lines = []
    for b in page.get_text("dict").get("blocks", []):
        for ln in b.get("lines", []):
            if ln.get("bbox"):
                lines.append(ln)
    lines.sort(key=lambda l: (round(l["bbox"][1], 1), l["bbox"][0]))
    i0 = 0
    for i, ln in enumerate(lines):
        if fitz.Rect(ln["bbox"]).intersects(start_box):
            i0 = i
            break
    want = max(20, int(len(_flat(text)) * 0.75))
    out, got = [], 0
    for ln in lines[i0:i0 + max_rows]:
        out.append(fitz.Rect(ln["bbox"]))
        got += sum(len(s.get("text", "")) for s in ln.get("spans", []))
        if got >= want:
            break
    return out


def expand_to_lines(page, box, margin=12):
    """把框撑到整行宽度，上下留一点白——只框半行读起来很别扭。"""
    import pymupdf as fitz
    if box is None:
        return None
    pad = fitz.Rect(box.x0 - margin, box.y0 - margin, box.x1 + margin, box.y1 + margin)
    try:
        lines = []
        for b in page.get_text("dict").get("blocks", []):
            lines.extend(b.get("lines", []))
        for ln in lines:
            lr = fitz.Rect(ln["bbox"])
            if lr.intersects(pad):
                pad |= lr
    except Exception:
        pass
    # 左右收到页边距以内，不留出页外的空白
    pad.x0 = max(pad.x0, page.rect.x0 + 12)
    pad.x1 = min(pad.x1, page.rect.x1 - 12)
    return pad & page.rect
