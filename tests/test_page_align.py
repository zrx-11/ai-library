"""页码跨版本对齐：软匹配（4-gram Jaccard + 保序 DP）的行为。

这些用例都用现场生成的 PDF，不依赖真实语料；真实语料上的数字在
报告 4.11.11 与 `docs/实验记录/24_页码跨版本对齐.md` 里。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import page_align  # noqa: E402

fitz = pytest.importorskip("pymupdf")


def _pdf(path, texts):
    doc = fitz.open()
    for t in texts:
        pg = doc.new_page()
        lines = t if isinstance(t, list) else ([t] if t else [])
        y = 80
        for ln in lines:
            pg.insert_text((50, y), ln, fontsize=9)
            y += 16
    doc.save(str(path))
    doc.close()
    return str(path)


def _page(seed, n=8, letters=False):
    """造一页互不相同的段落；不同 seed 之间几乎没有重合。

    用英文单词而不是中文：`insert_text` 的默认字体不带中文字形，写进去
    要么空页要么整页同样的替代符，两个版本会「整页完全一样」。
    """
    import random
    rnd = random.Random(seed)
    if letters:                 # 零重合的填充页：随机字母串
        return ["".join(rnd.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(70))
                for _ in range(n)]
    words = ["retrieval", "chunking", "index", "eval", "corpus", "vector",
             "query", "report", "chapter", "fusion", "recall", "rank",
             "incremental", "cache", "align", "offset"]
    return [" ".join(rnd.choice(words) for _ in range(9)) for _ in range(n)]


BODY = [
    "Chapter one introduces the corpus and the retrieval baseline.",
    "Chapter two describes the chunking policy and the overlap setting.",
    "Chapter three reports the nine configurations on the v3 query set.",
    "Chapter four walks through five real queries and two failures.",
    "Appendix A lists the reproduction steps and the environment.",
]


def test_identical_files_full_coverage(tmp_path):
    a = _pdf(tmp_path / "a.pdf", BODY)
    b = _pdf(tmp_path / "b.pdf", BODY)
    al = page_align.align(a, b)
    assert al["n_a"] == al["n_b"] == 5
    assert al["coverage"] == 1.0
    assert al["matched"] == 5
    for p in range(1, 6):
        assert page_align.map_page(p, al) == (p, "exact")


def test_inserted_page_shifts_the_rest(tmp_path):
    """中间插一页，后面整体 +1——这正是 44 页与 45 页的差别。"""
    a = _pdf(tmp_path / "a.pdf", BODY)
    b = _pdf(tmp_path / "b.pdf", BODY[:2] + ["An inserted page about drift testing."] + BODY[2:])
    al = page_align.align(a, b)
    assert al["n_a"] == 5 and al["n_b"] == 6
    assert page_align.map_page(1, al) == (1, "exact")
    assert page_align.map_page(2, al) == (2, "exact")
    assert page_align.map_page(3, al)[0] == 4
    assert page_align.map_page(5, al)[0] == 6


def test_rewritten_page_gets_offset_or_close(tmp_path):
    """整页改写会导致配不上，只能用锚点推算，不能硬报 exact。"""
    a = _pdf(tmp_path / "a.pdf", BODY)
    b = _pdf(tmp_path / "b.pdf", BODY[:2] + ["Completely different wording about something else entirely."] + BODY[3:])
    al = page_align.align(a, b)
    page, conf = page_align.map_page(3, al)
    assert conf in ("offset", "close"), conf
    assert page == 3


def test_textless_pdf_falls_back_to_shift(tmp_path):
    """没有文本层（扫描件/图片页）只能按页序平移，并明确标 textless。"""
    a = _pdf(tmp_path / "a.pdf", ["", "", ""])
    b = _pdf(tmp_path / "b.pdf", ["", "", "", ""])
    al = page_align.align(a, b)
    assert al["textless"] is True
    assert al["matched"] == 0
    page, conf = page_align.map_page(2, al)
    assert conf == "offset"
    assert page == 2


def test_out_of_range_page_is_clamped(tmp_path):
    a = _pdf(tmp_path / "a.pdf", BODY)
    b = _pdf(tmp_path / "b.pdf", BODY)
    al = page_align.align(a, b)
    page, _ = page_align.map_page(99, al)
    assert 1 <= page <= 5


def test_cache_is_reused(tmp_path, monkeypatch):
    a = _pdf(tmp_path / "a.pdf", BODY)
    b = _pdf(tmp_path / "b.pdf", BODY)
    page_align.align(a, b)
    calls = []
    real = page_align._pages

    def spy(p):
        calls.append(p)
        return real(p)

    monkeypatch.setattr(page_align, "_pages", spy)
    again = page_align.align(a, b)
    assert calls == []          # 命中磁盘缓存，没有再抽文本
    assert again["coverage"] == 1.0


def test_cache_invalidated_when_file_changes(tmp_path):
    a = _pdf(tmp_path / "a.pdf", BODY)
    b = _pdf(tmp_path / "b.pdf", BODY)
    page_align.align(a, b)
    _pdf(b, BODY + ["A newly appended appendix page."])
    fresh = page_align.align(b, a)
    assert fresh["n_a"] == 6 and fresh["n_b"] == 5

def test_rewrite_page_rescued_by_paragraphs(tmp_path):
    """整页 Jaccard 掉到 0.5 以下，但三段原样留着——按段落认回同一页，标 rewrite。

    真实数据里的对应现象：552→556 第 35 页，整页只 0.37，22 段里有 10 段
    一字不差。按页序插值会给到第 36 页，翻过去是另一节。
    """
    a_pages = [_page(s) for s in (11, 12, 13, 14, 15)]
    b_pages = [_page(s) for s in (11, 12, 13, 14, 15)]
    b_pages[2] = a_pages[2][:4] + _page(99, 4, letters=True)   # 前 4 段留着，后 4 段重写
    a = _pdf(tmp_path / "a.pdf", a_pages)
    b = _pdf(tmp_path / "b.pdf", b_pages)

    al = page_align.align(a, b, use_cache=False)
    assert page_align.map_page(3, al) == (3, "rewrite")
    assert page_align.map_page(1, al) == (1, "exact")


def test_unrelated_page_is_not_forced(tmp_path):
    """整页换成别的内容、段落也不重合时，只能给 offset，不能硬认成一页。"""
    a_pages = [_page(s) for s in (21, 22, 23, 24, 25)]
    b_pages = [_page(s) for s in (21, 22, 23, 24, 25)]
    b_pages[2] = _page(97, letters=True)
    a = _pdf(tmp_path / "a.pdf", a_pages)
    b = _pdf(tmp_path / "b.pdf", b_pages)

    al = page_align.align(a, b, use_cache=False)
    page, conf = page_align.map_page(3, al)
    assert conf == "offset", conf
    assert page == 3
