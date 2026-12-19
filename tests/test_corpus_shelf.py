"""语料库电子书 / 论文上架与书架分类、分页的回归测试。"""
import pytest

import app
import book_files
import corpus_shelf
import db
import paths


@pytest.fixture
def env(tmp_path, monkeypatch):
    root = tmp_path / "corpus"
    (root / "02_数学").mkdir(parents=True)
    (root / "02_数学" / "线性代数.pdf").write_bytes(b"%PDF-1.4 fake")
    (root / "02_数学" / "数学分析.epub").write_bytes(b"EPUB fake")
    (root / "10_论文" / "arXiv" / "01_数学_Math").mkdir(parents=True)
    (root / "10_论文" / "arXiv" / "01_数学_Math" / "001_math_1994_Kuang.pdf").write_bytes(b"%PDF-1.4 paper")
    (root / "_清单").mkdir()
    (root / "_清单" / "README.md").write_text("not a book", encoding="utf-8")
    (root / "01_数学建模").mkdir()
    (root / "01_数学建模" / "说明.txt").write_text("skip", encoding="utf-8")
    monkeypatch.setattr(book_files, "BOOK_DIR", root)
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    monkeypatch.setattr(paths, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(app, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(app, "COVERS", tmp_path / "covers")
    app.COVERS.mkdir()
    db.init_db()
    with app.app.test_client() as client:
        yield client, root, tmp_path


def _books():
    return [r for r in db.list_items("book")]


def test_import_corpus_registers_books_and_papers(env):
    client, root, tmp_path = env
    stats = corpus_shelf.import_corpus()
    assert stats["ok"] is True
    assert stats["found"] == 3 and stats["added"] == 3 and stats["updated"] == 0
    assert stats["categories"] == {"02_数学": 2, "10_论文": 1}
    rows = _books()
    assert len(rows) == 3
    by_title = {r["title"]: r for r in rows}
    assert set(by_title) == {"线性代数", "数学分析", "001_math_1994_Kuang"}
    for r in rows:
        assert r["type"] == "book" and r["source"] == "mount"
        assert r["path"] == r["abs_path"] and r["size"] > 0
    assert by_title["线性代数"]["fmt"] == "pdf" and by_title["线性代数"]["tags"] == "02_数学"
    assert by_title["数学分析"]["fmt"] == "epub"
    assert by_title["数学分析"]["tags"] == "02_数学"
    assert by_title["001_math_1994_Kuang"]["tags"] == "10_论文"
    assert all("_清单" not in r["path"] for r in rows)

    page = client.get("/").get_data(as_text=True)
    from json import dumps as _jd
    assert _jd("线性代数")[1:-1] in page and "001_math_1994_Kuang" in page
    assert str(tmp_path) not in page and str(tmp_path).replace("\\", "\\\\") not in page  # 首页不泄露本地路径
    assert "book-tag" in page and "more-books" in page and "sync-corpus" in page


def test_import_corpus_is_idempotent_and_updates_size(env):
    client, root, tmp_path = env
    corpus_shelf.import_corpus()
    first_count = len(_books())
    target = root / "02_数学" / "线性代数.pdf"
    target.write_bytes(b"%PDF-1.4 fake" + b"x" * 100)
    stats = corpus_shelf.import_corpus()
    assert stats["added"] == 0 and stats["updated"] == 3 and stats["found"] == 3
    rows = _books()
    assert len(rows) == first_count == 3
    row = next(r for r in rows if r["title"] == "线性代数")
    assert row["size"] == target.stat().st_size


def test_import_corpus_endpoint_and_missing_dir(env, monkeypatch):
    client, root, tmp_path = env
    r = client.post("/api/import_corpus")
    d = r.get_json()
    assert r.status_code == 200 and d["ok"] is True
    assert d["added"] == 3 and d["found"] == 3
    missing = tmp_path / "no-such-corpus"
    monkeypatch.setattr(book_files, "BOOK_DIR", missing)
    r2 = client.post("/api/import_corpus").get_json()
    assert r2["ok"] is True and r2["found"] == 0 and r2["added"] == 0


def test_index_uses_cover_file_scan(env):
    client, root, tmp_path = env
    iid = db.add_item("book", "有封面的书", "pdf", str(tmp_path / "x.pdf"))
    (app.COVERS / f"{iid}.png").write_bytes(b"png")
    db.add_item("book", "没有封面的书", "pdf", str(tmp_path / "y.pdf"))
    page = client.get("/").get_data(as_text=True)
    assert f"/api/cover/{iid}" in page
    assert "/api/cover/" + str(iid + 1) not in page


def _lecture(path, title="", heading=""):
    import pymupdf
    path.parent.mkdir(exist_ok=True)
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        if heading:
            page.insert_text((40, 60), heading, fontsize=20)
        pdf.set_metadata({"title": title})
        pdf.save(path)
    return path


def test_repair_preserves_id_collection_original_and_edited_titles(env, monkeypatch):
    client, root, _ = env
    folder = root / "11_课程讲义"
    title = "Algebraic Topology I: Lecture 3 Categories and Functors"
    path = _lecture(folder / ("c" * 32 + "_MIT18_905F16_lec3.pdf"), title)
    other = _lecture(folder / "18-615-notes.pdf", "Imported metadata")
    for p, label in [(other, "自订讲义"), (path, path.stem)]:
        iid = db.add_item("book", label, "pdf", str(p), source="mount", abs_path=str(p),
                          size=p.stat().st_size, mtime=p.stat().st_mtime)
    cid = db.add_category("我的课程")
    db.add_to_category(iid, cid)
    assert corpus_shelf.import_corpus(titles_only=True)["retitled"] == 1
    assert len(_books()) == 2 and {b["title"] for b in _books()} == {"自订讲义", title}
    item = db.category_items(cid)[0]
    assert (item["id"], item["path"], item["file_title"]) == (iid, str(path), path.stem)
    assert book_files.copies(path.stem)[0]["id"] == iid
    page = client.get("/").get_data(as_text=True)
    assert path.stem in page and title in page
    assert title in client.get(f"/read/{iid}").get_data(as_text=True)
    import book_titles
    monkeypatch.setattr(book_titles, "_pdf_title", lambda *_: pytest.fail("重复读取未变更的文件"))
    assert corpus_shelf.import_corpus()["retitled"] == 0
    assert client.post(f"/api/item/{iid}/edit", data={"title": "我改过的书名"}).get_json()["ok"]
    path.write_bytes(b"changed")
    corpus_shelf.import_corpus()
    assert db.get_item(iid)["title"] == "我改过的书名"
    assert db.get_item(iid)["file_title"] == path.stem


def test_discovers_heading_and_survives_damaged_pdf(env):
    client, root, _ = env
    folder = root / "11_课程讲义"
    _lecture(folder / "18-615-notes.pdf", "Untitled", "18.615: Introduction to Stochastic Processes")
    (folder / ("4" * 32 + "_MIT8_06S18ch2.pdf")).write_bytes(b"no pdf")
    (folder / ("e" * 32 + ".pdf")).write_bytes(b"no pdf")
    _lecture(folder / "我的讲义.pdf", "误用的模板标题")
    assert client.post("/api/import_corpus").get_json()["retitled"] == 3
    titles = {b["title"] for b in _books()}
    assert {"18.615: Introduction to Stochastic Processes", "MIT 8.06 S18 Chapter 2",
            "未题名文档 · eeeeeeee", "我的讲义"} <= titles


def test_local_catalog_requires_match_beyond_number(env):
    _, root, _ = env
    slug = "Kuang-Eigenfunctions-on-the-Finite-Poincare-Plane"
    folder = root / "10_论文"
    stems = ["001_math_1994_" + slug, "001_stat_1994_" + slug,
             "001_math_2018_" + slug, "001_math_1994_Kuang-Different-Title", "math_9411217v1"]
    for stem in stems:
        (folder / (stem + ".pdf")).write_bytes(b"offline")
    corpus_shelf.import_corpus()
    expected = "Eigenfunctions on the Finite Poincaré Plane"
    assert {b["file_title"] for b in _books() if b["title"] == expected} == {stems[0], stems[4]}
    assert set(stems[1:4]) <= {b["title"] for b in _books()}


def test_scan_folder_upgrades_old_record_and_handles_source_replacement(env):
    _, _, tmp = env
    import books
    path = _lecture(tmp / "mounted" / "lecture_notes.pdf", "First Course Title")
    iid = db.add_item("book", path.stem, "pdf", str(path), source="mount", abs_path=str(path))
    books.scan_mount_folders([str(path.parent)])
    assert db.get_item(iid)["title"] == "First Course Title"
    _lecture(tmp / "replacement.pdf", "Revised Course Title and New Edition").replace(path)
    books.scan_mount_folders([str(path.parent)])
    assert db.get_item(iid)["title"] == "Revised Course Title and New Edition"
    assert len(_books()) == 1
