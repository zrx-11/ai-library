"""DeepTutor 会话自动导出为书架笔记，以及从笔记续聊的回归测试。"""
import json
import os
import sqlite3

import pytest

import app as appmod
import db
import dt_notes
import paths


def _fake_history(tmp_path):
    root = tmp_path / "DeepTutor"
    data = root / "data" / "user"
    data.mkdir(parents=True)
    dbpath = data / "chat_history.db"
    con = sqlite3.connect(dbpath)
    con.executescript("""
        CREATE TABLE sessions(
            id TEXT PRIMARY KEY, title TEXT, created_at REAL, updated_at REAL,
            compressed_summary TEXT DEFAULT '', deleted_at REAL
        );
        CREATE TABLE messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT,
            content TEXT, capability TEXT, created_at REAL
        );
    """)
    con.execute(
        "INSERT INTO sessions(id,title,created_at,updated_at) VALUES(?,?,?,?)",
        ("sid1", "数学物理方法", 1000.0, 1001.0),
    )
    con.execute(
        "INSERT INTO messages(session_id,role,content,capability,created_at) VALUES(?,?,?,?,?)",
        ("sid1", "user", "什么是数学物理方法？", "chat", 1000.1),
    )
    con.execute(
        "INSERT INTO messages(session_id,role,content,capability,created_at) VALUES(?,?,?,?,?)",
        ("sid1", "assistant", "它是物理问题的数学方法。", "chat", 1000.2),
    )
    con.commit()
    con.close()
    return root, dbpath


@pytest.fixture
def env(tmp_path, monkeypatch):
    history, dbpath = _fake_history(tmp_path)
    monkeypatch.setenv("AILIB_DT_HOME", str(history))
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    monkeypatch.setattr(paths, "DATA_ROOT", tmp_path)
    db.init_db()
    return tmp_path, dbpath


def test_sync_session_creates_note_and_keeps_same_item(env):
    tmp_path, dbpath = env
    r = dt_notes.sync_session("sid1")
    assert r and r["id"] and r["created"] is True and r["title"] == "数学物理方法"
    item = db.get_item(r["id"])
    assert item["type"] == "note" and item["fmt"] == "markdown"
    assert item["source"] == "deeptutor"
    assert item["source_url"] == "deeptutor://session/sid1"
    assert "DeepTutor会话" in item["tags"]
    assert dt_notes.session_id_from_item(item) == "sid1"
    note_file = tmp_path / "snapshots" / "deeptutor_sid1.md"
    assert note_file.is_file()
    text = note_file.read_text(encoding="utf-8")
    assert "什么是数学物理方法？" in text and "它是物理问题的数学方法。" in text
    assert "第 1 轮" in text and "### 提问" in text and "### 回答" in text
    assert any(x["id"] == r["id"] and "数学物理方法" in (x["content"] or "")
               for x in db.shelf_items())

    con = sqlite3.connect(dbpath)
    con.execute(
        "INSERT INTO messages(session_id,role,content,capability,created_at) VALUES(?,?,?,?,?)",
        ("sid1", "user", "继续问一句？", "chat", 1002.1),
    )
    con.execute(
        "INSERT INTO messages(session_id,role,content,capability,created_at) VALUES(?,?,?,?,?)",
        ("sid1", "assistant", "继续回答。", "chat", 1002.2),
    )
    con.commit()
    con.close()

    again = dt_notes.sync_session("sid1")
    assert again and again["id"] == r["id"] and again["created"] is False
    text = note_file.read_text(encoding="utf-8")
    assert "继续问一句？" in text and "继续回答。" in text and "第 2 轮" in text
    c = db.conn()
    n = c.execute("SELECT COUNT(*) FROM items WHERE source_url=?", ("deeptutor://session/sid1",)).fetchone()[0]
    c.close()
    assert n == 1


def test_sync_session_handles_unknown_deleted_and_generic_title(env):
    tmp_path, dbpath = env
    assert dt_notes.sync_session("does-not-exist") is None
    assert dt_notes.sync_session("") is None
    con = sqlite3.connect(dbpath)
    con.execute(
        "INSERT INTO sessions(id,title,created_at,updated_at,deleted_at) VALUES(?,?,?,?,?)",
        ("gone", "已删会话", 1.0, 1.0, 1.0),
    )
    con.execute(
        "INSERT INTO messages(session_id,role,content,capability,created_at) VALUES(?,?,?,?,?)",
        ("gone", "user", "x", "chat", 1.0),
    )
    con.execute(
        "INSERT INTO sessions(id,title,created_at,updated_at) VALUES(?,?,?,?)",
        ("generic", "New conversation", 2.0, 2.0),
    )
    con.execute(
        "INSERT INTO messages(session_id,role,content,capability,created_at) VALUES(?,?,?,?,?)",
        ("generic", "user", "第一句真实问题", "chat", 2.0),
    )
    con.execute(
        "INSERT INTO messages(session_id,role,content,capability,created_at) VALUES(?,?,?,?,?)",
        ("generic", "assistant", "回答", "chat", 2.1),
    )
    con.commit()
    con.close()
    assert dt_notes.sync_session("gone") is None
    r = dt_notes.sync_session("generic")
    assert r and "第一句真实问题" in r["title"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    monkeypatch.setattr(paths, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(appmod, "DATA_ROOT", tmp_path)
    db.init_db()
    appmod.app.config.update(TESTING=True)
    with appmod.app.test_client() as c:
        yield c


def test_sync_all_imports_history_sessions(env):
    tmp_path, dbpath = env
    con = sqlite3.connect(dbpath)
    con.execute(
        "INSERT INTO sessions(id,title,created_at,updated_at,deleted_at) VALUES(?,?,?,?,?)",
        ("gone", "已删会话", 1.0, 1.0, 1.0),
    )
    con.execute(
        "INSERT INTO sessions(id,title,created_at,updated_at) VALUES(?,?,?,?)",
        ("empty", "空会话", 3.0, 3.0),
    )
    con.commit()
    con.close()
    stats = dt_notes.sync_all()
    assert stats["total"] == 2
    assert stats["created"] == 1 and stats["updated"] == 0 and stats["skipped"] == 1
    assert [x["id"] for x in stats["items"]] == [dt_notes.sync_session("sid1")["id"]]
    stats2 = dt_notes.sync_all()
    assert stats2["created"] == 0 and stats2["updated"] == 1


def test_import_sessions_endpoint(client, monkeypatch):
    monkeypatch.setattr(appmod.dt_notes, "sync_all",
                        lambda: {"total": 3, "created": 2, "updated": 1, "skipped": 0, "items": []})
    r = client.post("/api/deeptutor/import_sessions")
    d = r.get_json()
    assert r.status_code == 200 and d["ok"] is True and d["created"] == 2 and d["updated"] == 1


def test_index_has_deeptutor_note_entry(client):
    html = client.get("/").get_data(as_text=True)
    assert "导入 DeepTutor 历史会话" in html
    assert "/api/deeptutor/import_sessions" in html


def test_session_stream_continues_same_session_and_syncs_note(client, tmp_path, monkeypatch):
    note_path = tmp_path / "snapshots" / "deeptutor_sid1.md"
    note_path.parent.mkdir()
    note_path.write_text("# 数学物理方法\n\n旧内容\n", encoding="utf-8")
    iid = db.add_item(
        "note", "数学物理方法", "markdown", str(note_path), "旧内容",
        tags="笔记,DeepTutor会话", source_url="deeptutor://session/sid1",
        source="deeptutor",
    )
    calls = {}

    def fake_ask(q, kb, book, session):
        calls["ask"] = (q, kb, book, session)
        yield {"__ailib": "sid", "session": "sid1"}
        yield {"type": "content", "content": "新"}
        yield {"type": "content", "content": "回答"}
        yield {"type": "result", "metadata": {"response": "新回答"}}
        yield {"__ailib": "turn_end", "session": "sid1"}

    def fake_sync(sid):
        calls["sync"] = sid
        return {"id": iid, "title": "数学物理方法", "created": False}

    monkeypatch.setattr(appmod._dt, "ask", fake_ask)
    monkeypatch.setattr(appmod.dt_notes, "sync_session", fake_sync)

    r = client.post("/api/deeptutor/session_stream", json={"item_id": iid, "q": "继续讲讲"})
    assert r.status_code == 200
    assert "text/event-stream" in r.headers["Content-Type"]
    body = r.get_data(as_text=True)
    assert '"chunk": "新"' in body and '"chunk": "回答"' in body
    assert '"done": true' in body and '"note_id": ' + str(iid) in body
    assert calls["ask"] == ("继续讲讲", "", "", "sid1")
    assert calls["sync"] == "sid1"


def test_session_stream_rejects_unlinked_item(client):
    iid = db.add_item("note", "普通笔记", "markdown", "", "正文")
    r = client.post("/api/deeptutor/session_stream", json={"item_id": iid, "q": "你好"})
    assert r.status_code == 400 and r.get_json()["ok"] is False
    r = client.post("/api/deeptutor/session_stream", json={"item_id": 9999, "q": "你好"})
    assert r.status_code == 400


def test_deeptutor_endpoint_syncs_returned_session(client, monkeypatch):
    seen = {}

    def fake_run(cap, msg, extra=None):
        return {"ok": True, "text": "答案", "session": "sid-9"}

    def fake_sync(sid):
        seen["sid"] = sid
        return {"id": 42, "title": "会话", "created": True}

    import agent_dt
    monkeypatch.setattr(agent_dt, "dt_run", fake_run)
    monkeypatch.setattr(appmod.dt_notes, "sync_session", fake_sync)
    r = client.post("/api/deeptutor", json={"capability": "chat", "message": "问题"})
    d = r.get_json()
    assert d["ok"] is True and d["session"] == "sid-9" and d["note_id"] == 42
    assert seen["sid"] == "sid-9"


def test_reader_page_shows_resume_hint(client, tmp_path):
    note_path = tmp_path / "snapshots" / "deeptutor_sid1.md"
    note_path.parent.mkdir()
    note_path.write_text("# 数学物理方法\n\n正文\n", encoding="utf-8")
    iid = db.add_item(
        "note", "数学物理方法", "markdown", str(note_path), "正文",
        tags="笔记,DeepTutor会话", source_url="deeptutor://session/sid1",
        source="deeptutor",
    )
    html = client.get(f"/read/{iid}").get_data(as_text=True)
    assert "本笔记由 DeepTutor 会话自动同步" in html
    assert "继续这个 DeepTutor 会话" in html
    assert "/api/deeptutor/session_stream" in html