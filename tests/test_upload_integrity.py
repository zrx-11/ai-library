"""上传与合并的边界条件。使用临时库，禁止启动后台向量任务。"""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import os
from pathlib import Path

import pytest

import db
import dedupe
import paths


@pytest.fixture()
def library(tmp_path, monkeypatch):
    monkeypatch.delenv("AILIB_PASSWORD", raising=False)
    monkeypatch.setattr(paths, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    db.init_db()
    import app
    from rag import meta_probe
    monkeypatch.setattr(meta_probe, "count_book", lambda name: 0)
    monkeypatch.setattr(app, "_rag", {"state": "cold"})
    for module, name, subdir in [
        (app, "UPLOAD_BOOKS", "books"), (app, "COVERS", "covers"),
        (dedupe, "DATA", "."), (dedupe, "COVERS", "covers"),
        (dedupe, "CACHE", "hashes.json")
    ]:
        monkeypatch.setattr(module, name, tmp_path / subdir)
    return app.app


def upload(library, data=b"first", name="课本.txt"):
    with library.test_client() as client:
        return client.post("/api/upload_book", data={"file": (BytesIO(data), name)})


def test_upload_uses_pdf_title_and_keeps_searchable_name(library):
    import pymupdf
    title = "Quantum Physics III Chapter 7: Scattering"
    stem = "a" * 32 + "_MIT8_06S18ch7"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.set_metadata({"title": title})
        payload = doc.tobytes()
    book = upload(library, payload, stem + ".pdf").get_json()
    assert book["title"] == title
    assert db.get_item(book["id"])["file_title"] == stem
    assert upload(library, payload, "renamed.pdf").get_json()["id"] == book["id"]


def pair(tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    for p in a, b:
        p.write_bytes(b"book")
        db.add_item("book", "书", "txt", str(p))
    return a, b


def test_same_name_and_size_distinct_books(library):
    a = upload(library).get_json()
    b = upload(library, b"other").get_json()
    assert a["id"] != b["id"] and a["title"] == b["title"] == "课本"
    assert {Path(r["path"]).read_bytes() for r in db.list_items()} == {b"first", b"other"}


def test_upload_does_not_reuse_note(library, tmp_path):
    p = tmp_path / "笔记.txt"
    p.write_bytes(b"first")
    note = db.add_item("note", "笔记", "txt", str(p))
    book = upload(library).get_json()
    assert book["id"] != note
    assert library.test_client().get("/api/dupes").get_json()["n_groups"] == 0


def test_parallel_upload_reuses_single_copy(library, tmp_path):
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda i: upload(library, name=f"{i}.txt").get_json(), range(4)))
    assert len({(r["title"], r["id"]) for r in results}) == 1
    assert sum(bool(r.get("dedup")) for r in results) == 3
    assert len(db.list_items()) == len(list((tmp_path / "books").iterdir())) == 1


def test_empty_file_rejected(library, tmp_path):
    assert upload(library, b"").status_code == 400
    assert not db.list_items() and not list((tmp_path / "books").iterdir())


@pytest.mark.parametrize("stage", ["save", "probe", "insert"])
def test_failed_import_cleans_files(library, tmp_path, monkeypatch, stage):
    import books
    from werkzeug.datastructures import FileStorage

    def fail(*args, **kwargs):
        if stage == "save":
            Path(args[1]).write_bytes(b"partial")
        raise OSError("simulated")

    target, method = {"save": (FileStorage, "save"), "probe": (books, "probe"),
                      "insert": (db, "add_item")}[stage]
    monkeypatch.setattr(target, method, fail)
    result = upload(library)
    assert result.status_code == 500 and result.get_json()["ok"] is False
    assert not db.list_items() and not list((tmp_path / "books").iterdir())


def test_default_dry_run(library, tmp_path):
    files = pair(tmp_path)
    res = library.test_client().post("/api/dupes/apply").get_json()
    assert res["dry_run"] and res["merged"] == 1 and res["reclaim"] == 4
    assert all(p.exists() for p in files) and len(db.list_items()) == 2


def test_shared_file_survives_merge(library, tmp_path):
    p = tmp_path / "single.txt"
    p.write_bytes(b"book")
    for _ in range(2):
        db.add_item("book", "书", "txt", str(p))
    res = library.test_client().post("/api/dupes/apply?dry_run=0").get_json()
    assert res["merged"] == 1 and res["reclaim"] == res["plan"]["reclaim"] == 0
    assert len(db.list_items()) == 1 and p.read_bytes() == b"book"


@pytest.mark.parametrize("index", [0, 1])
def test_unchanged_timestamp_never_authorizes_delete(library, tmp_path, index):
    files = pair(tmp_path)
    client = library.test_client()
    assert client.get("/api/dupes").get_json()["n_groups"] == 1
    p = files[index]
    st = p.stat()
    p.write_bytes(b"edit")
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert client.post("/api/dupes/apply?dry_run=0").get_json()["merged"] == 0
    assert len(db.list_items()) == 2 and {f.read_bytes() for f in files} == {b"edit", b"book"}


def test_subsecond_rewrite_refreshes_preview(library, tmp_path):
    _, b = pair(tmp_path)
    client = library.test_client()
    assert client.get("/api/dupes").get_json()["n_groups"] == 1
    st = b.stat()
    b.write_bytes(b"edit")
    os.utime(b, ns=(st.st_atime_ns, st.st_mtime_ns + 500_000_000))
    assert client.get("/api/dupes").get_json()["n_groups"] == 0
