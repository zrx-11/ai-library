"""书架、阅读页与缓存隔离。每个场景只读写临时书库。"""
from pathlib import Path
import os

import pytest
import pymupdf

import app
import books
import db
import paths


@pytest.fixture
def browser(tmp_path, monkeypatch):
    monkeypatch.delenv("AILIB_PASSWORD", raising=False)
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    monkeypatch.setattr(paths, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(app, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(app, "COVERS", tmp_path / "covers")
    db.init_db()
    with app.app.test_client() as client:
        yield client


def make_pdf(path, label="A"):
    path.parent.mkdir(exist_ok=True)
    with pymupdf.open() as doc:
        doc.new_page(width=130, height=120).insert_text((25, 75), label, fontsize=42)
        doc.save(str(path))
    return path


def test_shelf_excludes_local_paths_and_book_bodies(browser, tmp_path):
    path = make_pdf(tmp_path / "internal-book-location.pdf")
    db.add_item("book", "study", "pdf", str(path), content="UNNEEDED-BOOK-BODY")
    db.add_item("note", "excerpt", "markdown", "", content="SEARCHABLE-NOTE")
    page = browser.get("/").get_data(as_text=True)
    assert "internal-book-location" not in page and "UNNEEDED-BOOK-BODY" not in page
    assert "study" in page and "SEARCHABLE-NOTE" in page


def test_same_basename_retains_distinct_pages(browser, tmp_path):
    first = make_pdf(tmp_path / "a" / "notes.pdf", "A")
    second = make_pdf(tmp_path / "b" / "notes.pdf", "B")
    a = db.add_item("book", "A", "pdf", str(first))
    b = db.add_item("book", "B", "pdf", str(second))
    url1 = browser.get(f"/api/pdf/{a}/0").get_json()["img"]
    url2 = browser.get(f"/api/pdf/{b}/0").get_json()["img"]
    assert url1 != url2
    with browser.get(url1) as r1, browser.get(url2) as r2:
        assert r1.data.startswith(b"\x89PNG") and r1.data != r2.data


def test_rerender_only_when_source_changes(browser, tmp_path):
    f = make_pdf(tmp_path / "edition.pdf")
    old, _ = books.pdf_page_image(f, 0)
    original = Path(old).read_bytes()
    os.utime(old, (1000, 1000))
    assert books.pdf_page_image(f, 0)[0] == old and Path(old).stat().st_mtime == 1000
    replacement = make_pdf(tmp_path / "new.pdf", "B")
    replacement.replace(f)
    os.utime(f, (2000, 2000))
    new, _ = books.pdf_page_image(f, 0)
    assert Path(new).read_bytes() != original


def test_independent_render_sizes(browser, tmp_path):
    f = make_pdf(tmp_path / "zoom.pdf")
    small, _ = books.pdf_page_image(f, 0, 55)
    large, _ = books.pdf_page_image(f, 0, 110)
    assert pymupdf.Pixmap(small).width < pymupdf.Pixmap(large).width


def test_resume_after_book_becomes_shorter(browser, tmp_path):
    f = make_pdf(tmp_path / "short.pdf")
    item = db.add_item("book", "short", "pdf", str(f))
    last = browser.get(f"/api/pdf/{item}/999").get_json()
    assert last["total"] == 1
    assert last["img"] == browser.get(f"/api/pdf/{item}/0").get_json()["img"]


def test_unavailable_pdf(browser, tmp_path):
    item = db.add_item("book", "missing", "pdf", str(tmp_path / "missing.pdf"))
    r = browser.get(f"/api/pdf/{item}/0")
    assert r.status_code == 404 and r.get_json()["ok"] is False


def test_invalid_pdf(browser, tmp_path):
    f = tmp_path / "corrupt.pdf"
    f.write_bytes(b"not a PDF")
    item = db.add_item("book", "bad", "pdf", str(f))
    r = browser.get(f"/api/pdf/{item}/0")
    assert r.status_code == 422 and r.get_json()["ok"] is False


def test_moved_archive_uses_full_local_copy_without_changing_record(browser, tmp_path):
    original = str(tmp_path / "old" / "snapshots" / "article.md")
    folder = tmp_path / "snapshots"
    folder.mkdir()
    body = "保存的正文。" * 60
    full = "# 阅读题目\n\n" + body + "\n\n**文末内容**"
    (folder / "article.md").write_text(full, encoding="utf-8")
    item = db.add_item("link", "阅读题目", "markdown", original, body, tags="网页存档")
    result = browser.get(f"/api/file/{item}")
    assert result.status_code == 200 and result.get_data(as_text=True) == full
    assert db.get_item(item)["path"] == original
    assert "文末内容" not in browser.get("/").get_data(as_text=True)


def test_same_filename_does_not_replace_other_note(browser, tmp_path):
    folder = tmp_path / "snapshots"
    folder.mkdir()
    (folder / "note.md").write_text("# 同名笔记\n\n无关内容", encoding="utf-8")
    old = str(tmp_path / "old" / "snapshots" / "note.md")
    iid = db.add_item("note", "笔记", "markdown", old, "我的记录")
    response = browser.get(f"/api/file/{iid}")
    assert response.status_code == 200 and response.get_data(as_text=True) == "我的记录"
    assert response.headers["X-Archive-Source"] == "saved"
    other = db.add_item("note", "无副本", "markdown", old, "")
    missing = browser.get(f"/api/file/{other}")
    assert missing.status_code == 404 and not missing.data


def test_backup_for_missing_snapshot_does_not_change_file_handling(browser, tmp_path):
    article = db.add_item("link", "缺文件", "markdown", "", "正文**仍在**")
    assert browser.get(f"/api/file/{article}").get_data(as_text=True) == "正文**仍在**"
    book = db.add_item("book", "书", "pdf", str(tmp_path / "missing.pdf"), "摘要")
    assert browser.get(f"/api/file/{book}").status_code == 404
    item = db.add_item("note", "本地笔记", "markdown", str(tmp_path / "empty.md"), "可用的记录")
    (tmp_path / "empty.md").write_text("   ", encoding="utf-8")
    assert browser.get(f"/api/file/{item}").get_data(as_text=True) == "可用的记录"
