"""临时书库端到端契约。模型以本机分片代替，测试不读取用户书库。"""
from pathlib import Path
from types import SimpleNamespace
import json
import sys

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import books
import db
import paths
import reading


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB", tmp_path / "test.db")
    monkeypatch.setattr(paths, "DATA_ROOT", tmp_path)
    monkeypatch.setenv("AILIB_PASSWORD", "")
    monkeypatch.setattr(app.agent, "configured", lambda: False)
    monkeypatch.setitem(app.app.config, "TESTING", True)
    db.init_db()
    with app.app.test_client() as c:
        yield c


def pdf_book(root, n=4):
    path = root / "中文讲义.pdf"
    with pymupdf.open() as doc:
        for i in range(1, n+1):
            page = doc.new_page()
            if i in (2, n):
                page.insert_text((60, 90), "Evidence from page %d" % i)
        doc.save(path)
    return db.add_item("book", "讲义", "pdf", str(path))


def events(response):
    assert response.mimetype == "text/event-stream"
    return [json.loads(line[6:]) for line in response.get_data(as_text=True).splitlines() if line]


def test_relocated_archive_same_text_or_fallback(client, tmp_path):
    prefix = "摘录是检索的依据。" * 80
    iid = db.add_item("link", "迁移的文章", "markdown", str(tmp_path / "old/snapshots/post.md"),
                      content=prefix)
    moved = tmp_path / "snapshots/post.md"
    moved.parent.mkdir()
    moved.write_text("# 新书架\n\n" + prefix + "完整正文结尾", encoding="utf-8-sig")
    snap = client.get(f"/api/file/{iid}")
    assert snap.headers["X-Archive-Source"] == "snapshot"
    assert snap.get_data(as_text=True).endswith("完整正文结尾")
    assert client.get(f"/api/study/item/{iid}").json["pages"][0]["text"].endswith("完整正文结尾")
    moved.write_text("# 同名文章\n\n不相关内容。", encoding="utf8")
    saved = client.get(f"/api/study/item/{iid}").json
    assert saved["source"] == "saved" and saved["pages"] == [{"page": 0, "text": prefix}]
    rows = client.post("/api/chat", json={"question": "摘录", "item_id": iid, "local_only": True}).json
    assert rows["meta"][0]["copy"] is True


def test_selection_respects_physical_page_and_scan(client, tmp_path):
    iid = pdf_book(tmp_path)
    url = f"/api/study/item/{iid}"
    assert [r["page"] for r in client.get(url+"?start=2&end=4").json["pages"]] == [2, 4]
    assert client.get(url+"?start=2").json["pages"] == [{"page": 2, "text": "Evidence from page 2"}]
    assert "OCR" in client.get(url+"?start=1").json["error"]
    for rng in ("?start=3&end=2", "?start=0", "?start=-5", "?start=5", "?end=1", "?start=1.5"):
        assert client.get(url+rng).status_code == 422
    q = {"item_id": iid, "local_only": True, "question": "evidence"}
    assert client.post("/api/chat", json=q).status_code == 400
    assert client.post("/api/chat", json={**q, "page": 2, "end_page": 4}).status_code == 400
    result = client.post("/api/chat", json={**q, "page": 2, "end_page": 3}).json
    assert [r["page"] for r in result["meta"]] == [2]


def test_long_pdf_can_be_read_by_page(client, tmp_path):
    url = f"/api/study/item/{pdf_book(tmp_path, 601)}"
    assert "600" in client.get(url).json["error"]
    assert client.get(url+"?start=601").json["pages"][0]["page"] == 601


def test_catalog_is_metadata_only_and_filters_groups(client, tmp_path):
    for _ in range(4):
        db.add_item("book", "课程讲义", "md", str(tmp_path/"private-only.md"),
                    file_title="old_fall", tags="算法", content="清单不含私有全文")
    db.add_item("link", "外部链接", "card", "", source_url="https://example.org/")
    q = dict(q="old_ 算法 MD", offset=2, limit=3)
    resp = client.get("/api/study/items", query_string=q)
    assert resp.cache_control.no_store
    assert resp.json["total"] == 4
    assert [r["id"] for r in resp.json["items"]] == [2, 1]
    assert set(resp.json["items"][0]) == {"id", "title", "fmt"}
    assert client.get("/api/study/items?limit=10&id=1").json["total"] == 1
    assert len(client.get("/api/study/items").json) == 4
    html = client.get("/read/1").get_data(as_text=True)
    assert "private-only.md" not in html and "清单不含私有全文" not in html
    assert client.get("/api/study/item/1").status_code == 422
    assert client.get("/api/text/1").status_code == 422
    assert client.get("/api/learnharness/catalog?q=old_fall").json["total"] == 4


def test_card_opens_original_only(client):
    iid = db.add_item("link", "仅有链接", "card", "", content="仅有标题", source_url="https://example.org/")
    html = client.get(f"/read/{iid}").get_data(as_text=True)
    assert 'href="https://example.org/"' in html and 'id="send-to-study"' not in html
    assert client.get(f"/api/study/item/{iid}").status_code == 422
    assert client.get(f"/api/learnharness/item/{iid}").status_code == 415


def test_text_bom_and_limits(client, tmp_path):
    path = tmp_path / "课本.md"
    for enc in ("utf-8", "utf-8-sig", "utf-16"):
        path.write_text("谁知盘中餐", encoding=enc)
        assert books.read_text(path) == "谁知盘中餐"
    iid = db.add_item("book", "课本", "md", str(path))
    assert client.get(f"/api/text/{iid}").json["text"] == "谁知盘中餐"
    assert client.get(f"/api/study/item/{iid}?start=1").status_code == 422
    path.write_text("甲"*500001, encoding="utf-8")
    assert client.get(f"/api/study/item/{iid}").status_code == 422
    reply = client.get(f"/api/learnharness/item/{iid}?max_chars=500").json
    assert reply["chars"] == 500001 and reply["truncated"] and reply["text"].count("甲") == 500


def test_local_evidence_never_uses_model_or_other_items(client, monkeypatch):
    monkeypatch.setattr(app.agent, "configured", lambda: True)
    monkeypatch.setattr(app.agent, "chat_stream", lambda *_: pytest.fail("不应生成"))
    monkeypatch.setattr(app.agent, "build_context", lambda *_: pytest.fail("不能自动换书"))
    db.add_item("note", "另一篇", "markdown", "", content="仅此出现的月亮")
    text = "甲"*598+"跨界原句"+"乙"*2400
    iid = db.add_item("note", "本篇", "markdown", "", content=text)
    query = {"question": "跨界原句", "item_id": iid, "local_only": True}
    result = client.post("/api/chat", json=query).json
    first = result["meta"][0]
    assert first["match"] == "phrase" and "跨界原句" in first["snippet"]
    assert first["snippet"] == text[first["offset"]:first["offset"]+600]
    assert result["local"] and all(r["id"] == iid for r in result["meta"])
    assert not client.post("/api/chat", json={**query, "question": "月亮"}).json["meta"]
    assert not client.post("/api/chat", json={**query, "question": "月亮", "local_only": False}).json["meta"]
    for bad in ({"item_id": True}, {"item_id": 2**64}, {"local_only": "false"}, {"question": "长"*1001}):
        assert client.post("/api/chat", json={**query, **bad}).status_code == 400


def test_explicit_model_uses_server_text_and_returns_sources_on_failure(client, monkeypatch):
    iid = db.add_item("note", "本篇", "markdown", "", content="学习材料原文")
    query = {"question": "概括全文", "item_id": iid, "local_only": False,
             "history": [{"role": "assistant", "content": "上次的书"}], "text": "外部提供的资料"}
    assert client.post("/api/chat", json=query).json["local"] is True
    monkeypatch.setattr(app.agent, "configured", lambda: True)
    recorded = []

    def stream(messages):
        recorded.extend(messages)
        yield "摘要〔1〕"

    monkeypatch.setattr(app.agent, "chat_stream", stream)
    frames = events(client.post("/api/chat", json=query))
    assert "学习材料原文" in recorded[-1]["content"] and len(recorded) == 2
    assert "外部提供的资料" not in str(recorded) and "上次的书" not in str(recorded)
    assert frames[0]["chunk"] == "摘要〔1〕" and frames[-1]["done"]
    assert frames[-1]["meta"][0]["match"] == "body"

    def fail(_):
        raise RuntimeError("本地调试栈不应回传")

    monkeypatch.setattr(app.agent, "chat_stream", fail)
    error = events(client.post("/api/chat", json=query))[-1]
    assert "本地调试栈" not in error["error"] and error["meta"] == frames[-1]["meta"]


def test_catalog_query_merges_int_and_str_ids_around_hit(client, monkeypatch):
    iid = db.add_item("book", "课程笔记", "txt", "", content="开头"*600+"交叉验证"+"正文"*50)
    db.add_item("problem", "交叉验证", "latex", "", content="练习")
    monkeypatch.setattr(app.agent, "_vec_ready", lambda: True)
    monkeypatch.setattr(app.agent, "_vector_retrieve", lambda *_: [
        dict(id=str(iid), title="旧名称", tags="", snippet="无关开头", score=0.91)])
    ctx, meta = app.agent.build_context("交叉验证")
    assert len(meta) == 2 and meta[0]["score"] == 0.91
    assert [m["kind"] for m in meta] == ["书籍", "题目"]
    assert "交叉验证" in meta[0]["snippet"] and "旧名称" not in ctx
    assert app.agent.context_prompt("课"*6100, "请回答", ["无效历史"])[-1]["content"].count("课") == 6000


def test_index_status_reports_actual_size_or_absence(client, monkeypatch, tmp_path):
    from rag import config
    monkeypatch.setenv("AILIB_LIGHTWEIGHT", "0")
    monkeypatch.setattr(app, "_rag", dict(app._rag, state="ready", searcher=SimpleNamespace(meta=[{}, {}])))
    assert client.get("/api/rag_status").json["chunks"] == 2
    monkeypatch.setattr(config, "INDEX_V2", tmp_path/"缺少索引")
    app._load_rag()
    d = client.get("/api/rag_status").json
    assert d["state"] == "error" and d["chunks"] is None
    assert str(tmp_path) not in d["error"]
    monkeypatch.setenv("AILIB_LIGHTWEIGHT", "1")
    assert app._rag_summary()["state"] == "disabled"
    monkeypatch.setenv("LEARNHARNESS_URL", "https://example.org/")
    assert app._learnharness_url() == app.LEARNHARNESS_DEFAULT_URL


def test_loopback_does_not_offer_nonfunctional_qr(client, monkeypatch):
    monkeypatch.setitem(app.app.config, "LOCAL_ONLY", True)
    monkeypatch.setattr(app, "lan_ip", lambda: pytest.fail("无需局域网探测"))
    html = client.get("/lan").get_data(as_text=True)
    assert "只在这台电脑上开放" in html and 'class="qr"' not in html


def test_template_password_is_empty_and_required_on_deployment(tmp_path):
    import os
    import subprocess

    for kind in ("systemd", "docker"):
        path = Path(app.__file__).parent / f"deploy/lightweight/{kind}.env.example"
        values = dict(line.split("=", 1) for line in path.read_text("utf8").splitlines()
                      if line and not line.startswith("#") and "=" in line)
        assert values["AILIB_PASSWORD"] == values["AILIB_EMBEDDING_API_KEY"] == ""
        assert values["AILIB_REQUIRE_PASSWORD"] == "1"
    env = {**os.environ, "AILIB_DATA": str(tmp_path), "AILIB_REQUIRE_PASSWORD": "1", "AILIB_PASSWORD": ""}
    p = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", "import app"],
                       env=env, cwd=Path(app.__file__).parent, capture_output=True)
    assert p.returncode and b"RuntimeError:" in p.stderr and b"AILIB_PASSWORD" in p.stderr
    assert not (tmp_path / "library.db").exists()


def test_study_busy_default_falls_back_but_explicit_port_is_respected(monkeypatch, capsys):
    import study
    real = study.ThreadingHTTPServer

    def bind(address, handler):
        if address[1] == 5088:
            raise OSError("occupied")
        return real(address, handler)

    monkeypatch.setattr(study, "ThreadingHTTPServer", bind)
    with study.open_desk() as server:
        assert server.server_port > 0 and "临时端口" in capsys.readouterr().out
    with pytest.raises(OSError):
        study.open_desk(5088)
