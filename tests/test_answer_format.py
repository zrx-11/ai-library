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
