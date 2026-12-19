"""book_files.resolve 的回归测试：书库路径优先，上传件回 items 表兜底。

上传路由用 UUID 保存文件，文件名里没有书名；检索结果只有书名，若只扫
`D:\\03-AI\\codex\\人工智能导论_大作业\\语料库\\书库`，上传的 PDF 就永远折不回路径，“看原书”会 404。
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


def test_build_reuses_cache_instead_of_walking(tmp_path, monkeypatch):
    """目录没变时读缓存，不再走一遍目录树（真实书库 6,402 个文件，扫一次约 10 秒）。"""
    library = tmp_path / "library"
    library.mkdir()
    (library / "《甲书》.pdf").write_bytes(b"%PDF-1.4\nA")
    (library / "《乙书》.pdf").write_bytes(b"%PDF-1.4\nB")
    monkeypatch.setattr(book_files, "BOOK_DIR", library)
    monkeypatch.setattr(book_files, "CACHE", tmp_path / "book_files.json")
    first = book_files.build(force=True)
    assert len(first) == 2

    # 模拟新进程：内存态清空，此时若还去 walk 就说明缓存没生效
    book_files._lock_state.update(map=None, root_mtime=None, file_mtime=None)

    def boom(*a, **k):
        raise AssertionError("目录没变却重扫了整棵树")

    monkeypatch.setattr(book_files.os, "walk", boom)
    second = book_files.build()
    assert second == first


def test_build_rescans_when_cache_root_mismatch(tmp_path, monkeypatch):
    """换了书库目录，旧缓存不能拿来用。"""
    a = tmp_path / "libA"
    b = tmp_path / "libB"
    a.mkdir()
    b.mkdir()
    (a / "《只在A》.pdf").write_bytes(b"%PDF-1.4\nA")
    (b / "《只在B》.pdf").write_bytes(b"%PDF-1.4\nB")
    cache = tmp_path / "book_files.json"
    monkeypatch.setattr(book_files, "CACHE", cache)
    monkeypatch.setattr(book_files, "BOOK_DIR", a)
    assert "只在a" in book_files.build(force=True)   # 键经过 norm()，已小写

    book_files._lock_state.update(map=None, root_mtime=None, file_mtime=None)
    monkeypatch.setattr(book_files, "BOOK_DIR", b)
    got = book_files.build()
    assert "只在b" in got and "只在a" not in got


def test_copies_lists_every_version(tmp_path, monkeypatch):
    """同名不同内容的多个版本要能列全，否则翻原书只能靠猜。"""
    monkeypatch.setattr(book_files, "BOOK_DIR", tmp_path / "library")
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    db.init_db()
    ids = []
    for i in range(3):
        p = tmp_path / f"v{i}.pdf"
        p.write_bytes(b"%PDF-1.4\n" + b"x" * (i + 1))   # 字节不同 = 不同版本
        ids.append(db.add_item("book", "多版本报告", "pdf", str(p)))

    got = book_files.copies("多版本报告")
    assert [c["id"] for c in got] == ids
    # 只有一份时也照常返回，不算歧义
    one = tmp_path / "single.pdf"
    one.write_bytes(b"%PDF-1.4 single")
    db.add_item("book", "独本", "pdf", str(one))
    assert len(book_files.copies("独本")) == 1
    assert book_files.copies("没有这本书") == []
