"""LearnHarness 本地桥接接口与首页入口的回归测试。"""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as appmod  # noqa: E402
import db  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    db.init_db()
    monkeypatch.setenv("AILIB_PASSWORD", "")
    monkeypatch.setenv("AILIB_WARMUP", "0")
    appmod.app.config.update(TESTING=True)
    with appmod.app.test_client() as c:
        yield c


def _seed(tmp_path):
    note_path = tmp_path / "notes" / "linear-algebra.md"
    note_path.parent.mkdir(parents=True, exist_ok=True)
    note_path.write_text("# 特征值笔记\n\n矩阵的特征值与特征向量。", encoding="utf-8")
    note_id = db.add_item("note", "线性代数笔记", "markdown", str(note_path), content="特征值")
    book_path = tmp_path / "books" / "calculus.txt"
    book_path.parent.mkdir(parents=True, exist_ok=True)
    book_path.write_text("第一章 极限\n极限是微积分的基础。", encoding="utf-8")
    book_id = db.add_item("book", "微积分入门", "txt", str(book_path), tags="数学,微积分")
    return book_id, note_id


def test_catalog_filters_and_hides_local_paths(client, tmp_path):
    book_id, note_id = _seed(tmp_path)
    d = client.get("/api/learnharness/catalog?q=微积分").get_json()
    assert d["ok"] is True
    assert d["total"] == 1
    assert d["items"][0]["id"] == book_id
    assert d["items"][0]["title"] == "微积分入门"
    assert "path" not in d["items"][0]
    assert "abs_path" not in d["items"][0]

    all_items = client.get("/api/learnharness/catalog?type=all&limit=10").get_json()
    assert all_items["total"] == 2
    assert all_items["totals"]["book"] == 1
    assert all_items["totals"]["note"] == 1

    notes = client.get("/api/learnharness/catalog?type=note").get_json()
    assert [it["id"] for it in notes["items"]] == [note_id]


def test_catalog_escapes_like_wildcards(client, tmp_path):
    _seed(tmp_path)
    d = client.get("/api/learnharness/catalog?q=%25").get_json()
    assert d["ok"] is True
    assert d["total"] == 0


def test_item_reads_note_and_text_book(client, tmp_path):
    book_id, note_id = _seed(tmp_path)
    note = client.get(f"/api/learnharness/item/{note_id}").get_json()
    assert note["ok"] is True
    assert "特征值" in note["text"]
    assert note["type"] == "note"

    book = client.get(f"/api/learnharness/item/{book_id}?max_chars=500").get_json()
    assert book["ok"] is True
    assert "极限" in book["text"]
    assert book["truncated"] is False

    missing = client.get("/api/learnharness/item/99999")
    assert missing.status_code == 404


def test_item_pdf_returns_guidance(client, tmp_path):
    p = tmp_path / "book.pdf"
    p.write_bytes(b"%PDF-1.4 fake")
    iid = db.add_item("book", "PDF 书", "pdf", str(p))
    r = client.get(f"/api/learnharness/item/{iid}")
    assert r.status_code == 415
    d = r.get_json()
    assert d["ok"] is False
    assert "zhishu_get_page_text" in d["msg"]


def test_status_and_index_entry(client, tmp_path, monkeypatch):
    _seed(tmp_path)
    monkeypatch.setenv("LEARNHARNESS_URL", "http://127.0.0.1:39999")
    monkeypatch.setenv("AILIB_BUILTIN_LEARNHARNESS", "0")
    monkeypatch.setitem(appmod._rag, "state", "idle")
    monkeypatch.setitem(appmod._rag, "note", "")
    monkeypatch.setitem(appmod._rag, "error", "")
    st = client.get("/api/learnharness/status").get_json()
    assert st["ok"] is True
    assert st["url"] == "http://127.0.0.1:39999"
    assert st["running"] is False
    assert st["library"]["books"] == 1
    assert st["library"]["notes"] == 1
    assert st["library"]["problems"] == 0
    assert st["rag"]["state"] == "idle"
    assert st["rag"]["note"] == ""
    assert st["rag"]["error"] == ""
    assert st["plugin"]["id"] == "zhishu-library"
    assert "zhishu_search_library" in st["plugin"]["tools"]

    html = client.get("/").get_data(as_text=True)
    assert 'id="learnharness-link"' in html
    assert "LearnHarness 学习工作台" in html
    assert "http://127.0.0.1:39999" in html
    assert "data-icon=\"learn\"" in html
    assert "learnharness-link" in html
    assert 'id="lh-rag"' in html
    assert "function warmupRag" in html
    assert "function describeRagState" in html


def test_status_falls_back_to_builtin(client, tmp_path, monkeypatch):
    _seed(tmp_path)
    monkeypatch.setenv("LEARNHARNESS_URL", "http://127.0.0.1:39999")
    monkeypatch.setenv("AILIB_BUILTIN_LEARNHARNESS", "1")
    st = client.get("/api/learnharness/status").get_json()
    assert st["ok"] is True
    assert st["url"] == "/learnharness"
    assert st["running"] is True
    assert st["builtin"] is True
    assert st["mode"] == "builtin"


def test_status_exposes_rag_error_bounded(client, tmp_path, monkeypatch):
    monkeypatch.setitem(appmod._rag, "state", "error")
    monkeypatch.setitem(appmod._rag, "error", "x" * 500)
    st = client.get("/api/learnharness/status").get_json()
    assert st["rag"]["state"] == "error"
    assert len(st["rag"]["error"]) == 300