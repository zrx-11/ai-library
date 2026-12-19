"""rag/extract.py 的单元测试：不载模型、不碰主索引。

PDF 用 PyMuPDF 现造两页，避免依赖仓库里的大文件；扫描件用空白页模拟。
"""

from pathlib import Path

import pytest

from rag.extract import to_text


def _make_pdf(path, pages=2, blank=False):
    import pymupdf as fitz

    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        if not blank:
            for line in range(6):
                page.insert_text(
                    (72, 90 + line * 24),
                    "Page %d line %d: retrieval augmented generation test text." % (i + 1, line + 1),
                    fontsize=11,
                )
    doc.save(str(path))
    doc.close()


def test_txt_passthrough(tmp_path):
    src = tmp_path / "note.md"
    src.write_text("# 标题\n\n正文" * 40, encoding="utf-8")
    out, info = to_text(src, out_dir=tmp_path / "out")
    assert out == src
    assert info["kind"] == "md"
    assert info["seconds"] == 0.0


def test_pdf_extracts_text(tmp_path):
    src = tmp_path / "two_pages.pdf"
    _make_pdf(src, pages=2)
    out, info = to_text(src, out_dir=tmp_path / "out")
    assert out.exists() and out != src
    text = out.read_text(encoding="utf-8")
    assert "retrieval augmented generation" in text
    assert "[[PAGE 1]]" in text and "[[PAGE 2]]" in text
    assert info["kind"] == "pdf"
    assert info["pages"] == 2
    assert 200 <= info["chars"] < len(text)


def test_scanned_pdf_raises(tmp_path):
    src = tmp_path / "blank.pdf"
    _make_pdf(src, pages=1, blank=True)
    with pytest.raises(RuntimeError, match="扫描件"):
        to_text(src, out_dir=tmp_path / "out")


def test_unsupported_suffix(tmp_path):
    src = tmp_path / "book.docx"
    src.write_bytes(b"not a real docx")
    with pytest.raises(ValueError, match="不支持"):
        to_text(src, out_dir=tmp_path / "out")
