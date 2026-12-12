"""book_files.resolve 的回归测试：书库路径优先，上传件回 items 表兜底。

上传路由用 UUID 保存文件，文件名里没有书名；检索结果只有书名，若只扫
`D:\\library\\书库`，上传的 PDF 就永远折不回路径，“看原书”会 404。
"""
import db
import book_files


def _touch_pdf(path):
    path.write_bytes(b"%PDF-1.4\n% test\n")
    return str(path)


def test_resolve_uploaded_book_from_db(tmp_path, monkeypatch):
    monkeypatch.setattr(book_files, "BOOK_DIR", tmp_path / "library")
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    db.init_db()
    uploaded = _touch_pdf(tmp_path / "a1b2c3d4.pdf")
    db.add_item("book", "上传的报告", "pdf", uploaded)

    rec = book_files.resolve("上传的报告")
    assert rec is not None
    assert rec["path"] == uploaded
    assert rec["ext"] == ".pdf"


def test_library_file_wins_over_db(tmp_path, monkeypatch):
    library = tmp_path / "library"
    library.mkdir()
    on_disk = _touch_pdf(library / "《同名书》[某社].pdf")
    monkeypatch.setattr(book_files, "BOOK_DIR", library)
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    db.init_db()
    other = _touch_pdf(tmp_path / "uuid.pdf")
    db.add_item("book", "同名书", "pdf", other)
    book_files.build(force=True)

    rec = book_files.resolve("同名书")
    assert rec["path"] == on_disk
