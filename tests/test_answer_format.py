"""DeepTutor 的分片、最终结果和 HTTP 响应必须保留 Markdown 原文。"""
import json

import agent_dt
import app


def frames(*items):
    return "\n".join(json.dumps(item, ensure_ascii=False) for item in items)


def chunk(text, role="finish"):
    return {"type": "content", "content": text, "metadata": {"call_role": role}}


def test_fallback_preserves_markdown_and_equation_boundaries():
    parts = ["*", "*模块", " ", "3**", "\n\n", "1. ", "波动方程 ", "$", r"\frac", "{a}", "{b}$"]
    output = frames(chunk("分析过程", "plan"), chunk("思考中", "narration"),
                    *(chunk(part) for part in parts))
    assert agent_dt._parse_ndjson(output) == "**模块 3**\n\n1. 波动方程 $\\frac{a}{b}$"


def test_unlabelled_content_keeps_table_layout():
    output = frames(chunk("|量|值|\n", ""), chunk("|---|---|", ""), chunk("\n", ""),
                    chunk("|x|2|", ""))
    assert agent_dt._parse_ndjson(output) == "|量|值|\n|---|---|\n|x|2|"


def test_result_takes_precedence_over_stream(monkeypatch):
    text = "**边界条件**\n\n1. 端点固定\n2. 已知初值"
    raw = frames(chunk("早期分片"), {"type": "result", "metadata": {"response": text}})
    assert agent_dt._parse_ndjson(raw) == text
    monkeypatch.delenv("AILIB_PASSWORD", raising=False)
    monkeypatch.setattr(agent_dt, "dt_run", lambda *args, **kw: {"ok": True, "text": text})
    with app.app.test_client() as client:
        result = client.post("/api/deeptutor", json={"message": "物理", "capability": "mastery_path"})
        assert result.get_json()["text"] == text


def test_dt_run_api_stream_yields_chunks_and_done(monkeypatch):
    class FakeAgent:
        @staticmethod
        def chat_stream(messages, temperature=0.3):
            yield "先看"
            yield "条件"

    monkeypatch.setattr(agent_dt, "_api_prepare",
                        lambda *a, **k: (FakeAgent, [], "chat", ""))
    monkeypatch.setattr(agent_dt, "_save_api_note", lambda m, a, c: (12, "笔记标题"))
    events = list(agent_dt.dt_run_api_stream("chat", "问题", kb="书库"))
    assert [e["chunk"] for e in events if e.get("chunk")] == ["先看", "条件"]
    done = [e for e in events if e.get("done")][-1]
    assert done["text"] == "先看条件" and done["note_id"] == 12 and done["mode"] == "api"


def test_deeptutor_stream_endpoint_sends_sse(monkeypatch):
    monkeypatch.setattr(agent_dt, "_should_use_api", lambda: True)

    def fake_stream(cap, msg, kb=""):
        yield {"stage": "正在连接模型…"}
        yield {"chunk": "第一段"}
        yield {"chunk": "第二段"}
        yield {"done": True, "mode": "api", "note_id": 3, "note_title": "笔记"}

    monkeypatch.setattr(agent_dt, "dt_run_api_stream", fake_stream)
    with app.app.test_client() as client:
        r = client.post("/api/deeptutor", json={"message": "问题", "stream": True})
        assert r.status_code == 200
        assert "text/event-stream" in r.content_type
        payloads = [json.loads(line[5:])
                    for line in r.get_data(as_text=True).splitlines()
                    if line.startswith("data:")]
    assert [p["chunk"] for p in payloads if "chunk" in p] == ["第一段", "第二段"]
    done = payloads[-1]
    assert done["done"] is True and done["note_id"] == 3 and done["engine"] == "api"


def test_client_is_reused_until_settings_change(monkeypatch):
    import sys
    import types
    import agent as agent_mod

    created = []

    class FakeOpenAI:
        def __init__(self, **kw):
            self.kw = kw
            created.append(self)

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=FakeOpenAI))
    monkeypatch.setattr(agent_mod, "_clients", {})
    settings = {"base_url": "https://a.example/v1", "api_key": "sk-a"}
    monkeypatch.setattr(agent_mod, "get_setting", lambda k: settings.get(k, ""))
    c1 = agent_mod._client()
    c2 = agent_mod._client()
    assert c1 is c2 and len(created) == 1
    settings.update(base_url="https://b.example/v1", api_key="sk-b")
    c3 = agent_mod._client()
    assert c3 is not c1 and len(created) == 2
