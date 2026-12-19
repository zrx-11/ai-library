"""轻量模式（AILIB_LIGHTWEIGHT=1）的行为测试。"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_lightweight_app_endpoints(tmp_path):
    code = r'''
import os
from io import BytesIO
os.environ["AILIB_DATA"] = os.environ["SMOKE_DATA"]
import app as appmod

c = appmod.app.test_client()
h = c.get("/api/health").get_json()
assert h == {"ok": True, "service": "ai-library", "lightweight": True}, h
assert c.get("/api/rag_status").get_json()["state"] == "disabled"
assert c.post("/api/rag_warmup").get_json()["state"] == "disabled"
assert c.get("/api/rag_books").status_code == 503
r = c.post("/api/rag_search", json={"q": "人工智能"})
assert r.status_code == 503 and r.get_json()["state"] == "disabled"
r = c.post("/api/rag_index_book", json={"path": os.environ["SMOKE_BOOK"]})
assert r.status_code == 503

o = c.get("/api/ocr_status").get_json()
assert o["backend"] == "off", o
assert o["available"] is False, o
assert o["engines"] == [], o

n, msg = appmod.agent.index_all()
assert n == 0 and "关键词检索" in msg, (n, msg)
ctx, meta = appmod.agent.build_context("人工智能")
assert isinstance(ctx, str) and isinstance(meta, list)

r = c.post("/api/upload_problem", data={"file": (BytesIO(b"fake-image"), "q.png")},
           content_type="multipart/form-data")
j = r.get_json()
assert j and j.get("ok") and j.get("latex") == "", j
assert "轻量模式" in (j.get("warn") or ""), j
print("LIGHTWEIGHT_OK")
'''
    env = dict(
        os.environ,
        SMOKE_DATA=str(tmp_path),
        SMOKE_BOOK=str(ROOT / "requirements.txt"),
        PYTHONPATH=str(ROOT),
        AILIB_LIGHTWEIGHT="1",
        AILIB_WARMUP="0",
        AILIB_PASSWORD="",
    )
    p = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stdout + "\n" + p.stderr
    assert "LIGHTWEIGHT_OK" in p.stdout


def test_embedding_endpoint_and_order(monkeypatch):
    import lightweight

    monkeypatch.setenv("AILIB_EMBEDDING_BASE_URL", "https://api.example.com/v1")
    assert lightweight.embedding_config()["endpoint"] == "https://api.example.com/v1/embeddings"
    monkeypatch.setenv("AILIB_EMBEDDING_BASE_URL", "https://api.example.com/v1/embeddings")
    assert lightweight.embedding_config()["endpoint"] == "https://api.example.com/v1/embeddings"

    class Resp:
        status_code = 200

        @staticmethod
        def json():
            return {"data": [
                {"index": 1, "embedding": [0.3, 0.4]},
                {"index": 0, "embedding": [0.1, 0.2]},
            ]}

    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen["url"] = url
        seen["payload"] = json
        return Resp()

    monkeypatch.setattr(lightweight.requests, "post", fake_post)
    monkeypatch.setenv("AILIB_EMBEDDING_MODEL", "fake-embed")
    out = lightweight.embed_texts(["甲", "乙"])
    assert out == [[0.1, 0.2], [0.3, 0.4]]
    assert seen["url"].endswith("/v1/embeddings")
    assert seen["payload"]["model"] == "fake-embed"
    assert seen["payload"]["input"] == ["甲", "乙"]