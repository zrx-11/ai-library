"""接口层回归测试：走 Flask 的 test client，把"靠手点"的那几条路钉住。

报告的表 4-16 自己写过：自动化测试只覆盖结果层/增量/队列/抽取/路径解析，
接口层与前端仍靠手点。这里补的是路由：去重接口的返回结构、合并的
dry-run 语义、未知书目的 404、重复上传的复用。

app.py 在 import 时就把 paths.DATA_ROOT 解析成常量，所以这里把所有会
写盘的模块常量都改指到 tmp，不碰真实库。
"""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as appmod  # noqa: E402
import db  # noqa: E402
import dedupe  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(appmod, "UPLOAD_BOOKS", tmp_path / "books")
    monkeypatch.setattr(appmod, "COVERS", tmp_path / "covers")
    monkeypatch.setattr(dedupe, "DATA", tmp_path)
    monkeypatch.setattr(dedupe, "COVERS", tmp_path / "covers")
    monkeypatch.setattr(dedupe, "CACHE", tmp_path / "hashes.json")
    (tmp_path / "books").mkdir(exist_ok=True)
    (tmp_path / "covers").mkdir(exist_ok=True)
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    db.init_db()
    appmod.app.config.update(TESTING=True)
    with appmod.app.test_client() as c:
        yield c


def _seed_pair(tmp_path, payload=b"same book bytes"):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_bytes(payload)
    b.write_bytes(payload)
    ia = db.add_item("book", "重复的书", "txt", str(a))
    ib = db.add_item("book", "重复的书", "txt", str(b))
    return ia, ib


def test_dupes_empty(client):
    r = client.get("/api/dupes")
    assert r.status_code == 200
    d = r.get_json()
    assert d["ok"] is True
    assert d["n_groups"] == 0
    assert d["reclaim"] == 0


def test_dupes_reports_group(client, tmp_path):
    _seed_pair(tmp_path)
    d = client.get("/api/dupes").get_json()
    assert d["n_groups"] == 1
    g = d["groups"][0]
    assert set(g) >= {"sha", "size", "keep", "drop", "ids", "reclaim"}
    assert d["reclaim"] == len(b"same book bytes")


def test_dupes_apply_dry_run_keeps_files(client, tmp_path):
    ia, ib = _seed_pair(tmp_path)
    r = client.post("/api/dupes/apply?dry_run=1")
    assert r.status_code == 200
    d = r.get_json()
    assert d["dry_run"] is True
    assert d["merged"] == 1
    assert (tmp_path / "a.txt").exists() and (tmp_path / "b.txt").exists()
    assert db.get_item(ia) and db.get_item(ib)


def test_book_page_unknown_book_404(client):
    r = client.get("/api/book_page?book=根本没有这本书&page=1")
    assert r.status_code == 404
    assert r.get_json()["ok"] is False


def test_book_page_bad_page_arg_not_500(client):
    r = client.get("/api/book_page?book=没有这本书&page=abc")
    assert r.status_code == 404       # 参数非法只回落成 1，不该 500


def test_book_resolve_flags_versions(client, tmp_path, monkeypatch):
    """同名多版本要在 resolve 里显式报出来，不能只给最新的一份。"""
    import book_files
    monkeypatch.setattr(book_files, "BOOK_DIR", tmp_path / "library")
    p1, p2 = tmp_path / "v1.pdf", tmp_path / "v2.pdf"
    p1.write_bytes(b"%PDF-1.4\nold version")
    p2.write_bytes(b"%PDF-1.4\nnew version longer")
    db.add_item("book", "两版报告", "pdf", str(p1))
    db.add_item("book", "两版报告", "pdf", str(p2))

    d = client.get("/api/book_resolve?book=两版报告").get_json()
    assert d["ok"] is True
    assert d["ambiguous"] == 2
    assert len(d["copies"]) == 2
    assert "版本" in d["note"]


def test_page_map_unknown_and_bad_args(client, tmp_path, monkeypatch):
    import book_files
    monkeypatch.setattr(book_files, "BOOK_DIR", tmp_path / "library")
    assert client.get("/api/page_map?book=没有这本书&page=1").status_code == 404
    p = tmp_path / "only.pdf"
    p.write_bytes(b"%PDF-1.4\n")
    db.add_item("book", "单版本", "pdf", str(p))
    assert client.get("/api/page_map?book=单版本&page=1").status_code == 404   # 只有一版


def test_page_map_between_versions(client, tmp_path, monkeypatch):
    """45 页对 44 页：中间插一页，后面整体 +1。"""
    import book_files
    import pymupdf as fitz
    monkeypatch.setattr(book_files, "BOOK_DIR", tmp_path / "library")

    body = ["Alpha section on corpus and baseline.",
            "Beta section on chunking policy.",
            "Gamma section on nine configurations.",
            "Delta section on five walkthrough queries.",
            "Appendix on reproduction steps."]

    def mk(name, texts):
        d = fitz.open()
        for t in texts:
            pg = d.new_page()
            pg.insert_text((60, 90), t, fontsize=11)
        d.save(str(tmp_path / name))
        d.close()
        return str(tmp_path / name)

    older = db.add_item("book", "两版书", "pdf", mk("old.pdf", body))
    newer = db.add_item("book", "两版书", "pdf",
                        mk("new.pdf", body[:2] + ["Inserted page about drift."] + body[2:]))

    r = client.get("/api/book_resolve?book=两版书").get_json()
    assert r["ambiguous"] == 2
    cur = r["current"]
    other = older if cur == newer else newer      # 不依赖 resolve 挑哪一份

    d = client.get("/api/page_map",
                   query_string={"book": "两版书", "page": 3, "to": other}).get_json()
    assert d["ok"] is True, d.get("msg")
    assert d["from"]["pages"] == 6 and d["to"]["pages"] == 5
    # 第 3 页是插入页，在旧版里没有对应，只能按锚点推算
    assert d["target"] == 2 and d["confidence"] == "offset"

    d2 = client.get("/api/page_map",
                    query_string={"book": "两版书", "page": 4, "to": other}).get_json()
    assert d2["target"] == 3 and d2["confidence"] == "exact"     # Gamma 页原样保留

    d3 = client.get("/api/page_map",
                    query_string={"book": "两版书", "page": 6, "to": other}).get_json()
    assert d3["target"] == 5

    assert client.get("/api/page_map", query_string={"book": "两版书", "page": 0}).status_code == 400
    assert client.get("/api/page_map", query_string={"book": "两版书", "page": 99}).status_code == 400
    assert client.get("/api/page_map",
                      query_string={"book": "两版书", "page": 1, "to": 999999}).status_code == 404


def test_book_page_maps_from_other_version(client, tmp_path, monkeypatch):
    """检索命中的页码来自旧版，打开新版时要自动换算，而不是按数字翻。"""
    import book_files
    import pymupdf as fitz
    monkeypatch.setattr(book_files, "BOOK_DIR", tmp_path / "library")

    body = ["Alpha page about corpus.", "Beta page about chunks.",
            "Gamma page about configurations.", "Delta page about queries."]

    def mk(name, texts):
        d = fitz.open()
        for t in texts:
            pg = d.new_page()
            pg.insert_text((60, 90), t, fontsize=11)
        d.save(str(tmp_path / name))
        d.close()
        return str(tmp_path / name)

    old_id = db.add_item("book", "翻页书", "pdf", mk("o.pdf", body))
    db.add_item("book", "翻页书", "pdf",
                mk("n.pdf", body[:1] + ["Inserted page."] + body[1:]))

    r = client.get("/api/book_page", query_string={"book": "翻页书", "page": 3, "from": old_id})
    assert r.status_code == 200
    assert r.headers["X-Pages"] == "5"
    assert r.headers["X-Page"] == "4"          # 旧版第 3 页 = 新版第 4 页
    assert r.headers["X-Mapped"] == "1"

    r2 = client.get("/api/book_page_text", query_string={"book": "翻页书", "page": 3, "from": old_id})
    d = r2.get_json()
    assert d["page"] == 4 and "Gamma" in d["text"]
    assert d["mapped"]["confidence"] == "exact"

    # from 省略时页码不动
    r3 = client.get("/api/book_page_text", query_string={"book": "翻页书", "page": 3})
    assert r3.get_json()["page"] == 3 and r3.get_json()["mapped"] is None


def test_upload_same_file_twice_reuses_item(client, tmp_path):
    payload = b"upload me twice\n"
    first = client.post("/api/upload_book",
                        data={"file": (io.BytesIO(payload), "同一本.txt")},
                        content_type="multipart/form-data").get_json()
    assert first["ok"] and not first.get("dedup")
    n_after_first = len(list((tmp_path / "books").iterdir()))

    second = client.post("/api/upload_book",
                         data={"file": (io.BytesIO(payload), "同一本.txt")},
                         content_type="multipart/form-data").get_json()
    assert second["ok"] is True
    assert second.get("dedup") is True
    assert second["id"] == first["id"]
    # 第二次不该在 data/books 下留第二份副本
    assert len(list((tmp_path / "books").iterdir())) == n_after_first == 1
    assert db.get_item(first["id"])["path"] == str(tmp_path / "books" / os.listdir(
        tmp_path / "books")[0])


def test_upload_same_bytes_different_name_same_item(client):
    """改文件名再传一次同一份内容，也算重复。"""
    payload = b"rename me\n"
    a = client.post("/api/upload_book",
                    data={"file": (io.BytesIO(payload), "甲.txt")},
                    content_type="multipart/form-data").get_json()
    b = client.post("/api/upload_book",
                    data={"file": (io.BytesIO(payload), "乙.txt")},
                    content_type="multipart/form-data").get_json()
    assert b["id"] == a["id"]
    assert b.get("dedup") is True