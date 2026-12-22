"""learnharness_builtin.py — LearnHarness 学习工作台「内置 API 版」。

完整版 LearnHarness 是 2.9GB 的 Node/Next.js 桌面应用，官方没有 Linux arm64 构建，
无法塞进手机单 APK。这里在知枢书库 Flask 应用内内置一个轻量学习工作台：
- 书架检索：浏览书籍、笔记、题目（复用 /api/learnharness/catalog）；
- 学习问答：基于书库 RAG 或选中的书/笔记问答（复用 /api/chat）；
- 出题自测：调用「设置」里同一个模型 API 生成练习与解析；
- 保存笔记：把问答/练习结果写回书架「链接与笔记」。
不需要 Node，不需要 3000 端口，也不需要额外软件。
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

from flask import jsonify, render_template, request

import agent
import db
import paths


def enabled() -> bool:
    raw = (os.environ.get("AILIB_BUILTIN_LEARNHARNESS") or "1").strip().lower()
    return raw not in ("0", "false", "off", "no")


def _counts() -> dict:
    c = db.conn()
    try:
        counts = {row["type"]: row["n"] for row in
                  c.execute("SELECT type, COUNT(*) AS n FROM items GROUP BY type")}
    except Exception:
        counts = {}
    finally:
        c.close()
    return {
        "books": counts.get("book", 0),
        "notes": counts.get("note", 0),
        "links": counts.get("link", 0),
        "problems": counts.get("problem", 0),
    }


def _trim_error(err) -> str:
    text = str(err or "")
    text = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "sk-***", text)
    return text[:300]


def _item_excerpt(iid: int, max_chars: int = 5000):
    """读取条目原文节选（仅文本类，供出题参考；PDF 不在这里解析）。"""
    item = db.get_item(iid)
    if not item:
        return None, ""
    text = str(item.get("content") or "").strip()
    if not text:
        path = str(item.get("path") or "")
        fmt = str(item.get("fmt") or "").lower()
        if path and fmt in ("txt", "md", "markdown"):
            try:
                text = Path(path).read_text(encoding="utf-8", errors="ignore").strip()
            except OSError:
                text = ""
    return item, text[:max_chars]


def _call_model(msgs, temperature=0.4) -> str:
    """优先流式累积，失败再退回非流式；返回完整文本。"""
    try:
        parts = []
        for chunk in agent.chat_stream(msgs, temperature=temperature):
            if chunk:
                parts.append(chunk)
        text = "".join(parts).strip()
        if text:
            return text
    except Exception:
        pass
    return (agent.chat(msgs, temperature=temperature) or "").strip()


def register(app):
    @app.get("/learnharness")
    def learnharness_page():
        return render_template(
            "learnharness.html",
            api_configured=agent.configured(),
            library=_counts(),
            demo=bool(app.config.get("DEMO_MODE")),
        )

    @app.get("/api/lh/status")
    def lh_status():
        return jsonify(ok=True, mode="builtin", api_configured=agent.configured(),
                       library=_counts())

    @app.post("/api/lh/quiz")
    def lh_quiz():
        data = request.get_json(silent=True) or {}
        topic = str(data.get("topic") or "").strip()[:300]
        raw_iid = data.get("item_id")
        try:
            count = max(1, min(int(data.get("count") or 5), 10))
        except (TypeError, ValueError):
            count = 5
        if not topic and raw_iid in (None, "", 0):
            return jsonify(ok=False, msg="请输入出题主题，或先选择一本书。"), 400
        if not agent.configured():
            return jsonify(ok=False, msg="尚未配置模型 API：请回知枢「设置」填写 Base URL / API Key / 模型。"), 400

        material = ""
        item_id = None
        if raw_iid not in (None, "", 0):
            try:
                item_id = int(raw_iid)
            except (TypeError, ValueError):
                item_id = None
            if item_id:
                item, excerpt = _item_excerpt(item_id, 5000)
                if item:
                    if not topic:
                        topic = str(item.get("title") or "当前材料")
                    if excerpt:
                        material += f"材料《{item.get('title') or '未命名'}》原文节选：\n{excerpt}\n\n"
        if topic and not material:
            try:
                ctx, _meta = agent.build_context(topic, top_k=4)
            except Exception:
                ctx = ""
            if ctx:
                material = "知枢书库检索片段：\n" + ctx[:5000] + "\n\n"

        system = (
            "你是 LearnHarness 学习工作台的内置出题助手。请根据用户给出的主题和参考资料出题，"
            "重点检验理解与迁移，不要只考死记硬背。\n"
            "输出格式：\n"
            "## 练习：<主题>\n"
            "每题包含题干、难度（基础/进阶）、提示；最后单独一节「## 参考答案与解析」。\n"
            "公式使用 LaTeX（行内 $...$，独立公式 $$...$$）。参考资料不足时可基于通用知识出题，"
            "但不要编造引用或来源。"
        )
        user = f"主题：{topic}\n题目数量：{count}\n\n{material}"
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            text = _call_model(msgs, temperature=0.4)
        except Exception as e:
            return jsonify(ok=False, msg="模型 API 调用失败：" + _trim_error(e)), 502
        if not text:
            return jsonify(ok=False, msg="模型没有返回内容，请检查 API 配置或稍后重试。"), 502
        return jsonify(ok=True, quiz=text, topic=topic, item_id=item_id)

    @app.post("/api/lh/note")
    def lh_note():
        data = request.get_json(silent=True) or {}
        title = str(data.get("title") or "").strip()[:80] or "学习笔记"
        content = str(data.get("content") or "").strip()
        if not content:
            return jsonify(ok=False, msg="没有可保存的内容。"), 400
        content = content[:60000]
        snap_dir = Path(paths.DATA_ROOT) / "snapshots"
        snap_dir.mkdir(parents=True, exist_ok=True)
        path = snap_dir / f"learnharness_{int(time.time())}_{os.getpid()}.md"
        md = (
            f"# {title}\n\n"
            f"> 来源：LearnHarness 学习工作台（内置 API 版）· {time.strftime('%Y-%m-%d %H:%M')}\n\n"
            f"{content}\n"
        )
        try:
            path.write_text(md, encoding="utf-8")
        except OSError:
            pass
        try:
            iid = db.add_item("note", title, "markdown", str(path), md[:50000],
                              tags="笔记,LearnHarness")
        except Exception as e:
            return jsonify(ok=False, msg="保存笔记失败：" + type(e).__name__), 500
        return jsonify(ok=True, id=iid, title=title)
