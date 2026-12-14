"""页码跨版本对齐：软匹配（4-gram Jaccard + 保序 DP）的行为。

这些用例都用现场生成的 PDF，不依赖真实语料；真实语料上的数字在
报告 4.11.11 与 `docs/实验记录/16_页码跨版本对齐.md` 里。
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
        if t:
            pg.insert_text((60, 90), t, fontsize=11)
    doc.save(str(path))
    doc.close()
    return str(path)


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