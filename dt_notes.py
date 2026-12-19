"""dt_notes.py — DeepTutor 会话自动导出为书架 Markdown 笔记，并保留原会话引用。

笔记条目：
- type='note'，fmt='markdown'
- source='deeptutor'，source_url='deeptutor://session/<session_id>'
- path 指向 data/snapshots/deeptutor_<session_id>.md
- tags 默认「笔记,DeepTutor会话」

阅读页识别 source_url 后，会把底部提问发回同一个 DeepTutor 会话，
回答结束后重新生成本笔记的 Markdown（同一会话只维护一条笔记，不重复创建）。
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

import db
import paths

PREFIX = "deeptutor://session/"
DEFAULT_TAGS = "笔记,DeepTutor会话"
MAX_DB_CONTENT = 50000
_lock = threading.Lock()


def dt_home() -> Path:
    """与 agent_dt.py 使用同一套 DeepTutor 根目录解析。"""
    return Path(
        os.environ.get("AILIB_DT_HOME")
        or os.environ.get("DEEPTUTOR_ROOT")
        or (paths.BASE.parent / "DeepTutor")
    )


def history_db() -> Path:
    return dt_home() / "data" / "user" / "chat_history.db"


def session_url(session_id: str) -> str:
    return PREFIX + session_id


def session_id_from_item(item) -> str:
    """从书架条目读取绑定的 DeepTutor 会话 ID；不是会话笔记返回空串。"""
    if not item:
        return ""
    url = str(item.get("source_url") or "")
    if url.startswith(PREFIX):
        return url[len(PREFIX):].strip()
    return ""


def list_sessions() -> list:
    """列出 DeepTutor 中未删除的会话（按更新时间倒序）。"""
    path = history_db()
    if not path.is_file():
        return []
    con = sqlite3.connect(str(path), timeout=5)
    con.row_factory = sqlite3.Row
    try:
        try:
            rows = con.execute(
                "SELECT id,title,created_at,updated_at,deleted_at FROM sessions "
                "ORDER BY updated_at DESC, created_at DESC"
            ).fetchall()
        except sqlite3.OperationalError:
            rows = con.execute(
                "SELECT id,title,created_at,updated_at FROM sessions "
                "ORDER BY updated_at DESC, created_at DESC"
            ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    out = []
    for r in rows:
        d = dict(r)
        if d.get("deleted_at"):
            continue
        out.append(d)
    return out


def _find_note(session_id: str):
    c = db.conn()
    try:
        row = c.execute(
            "SELECT * FROM items WHERE type='note' AND source_url=? ORDER BY id LIMIT 1",
            (session_url(session_id),),
        ).fetchone()
        return dict(row) if row else None
    finally:
        c.close()


def _read_session(session_id: str):
    path = history_db()
    if not path.is_file():
        return None, []
    con = sqlite3.connect(str(path), timeout=5)
    con.row_factory = sqlite3.Row
    try:
        try:
            session = con.execute(
                "SELECT id,title,created_at,updated_at,deleted_at FROM sessions WHERE id=?",
                (session_id,),
            ).fetchone()
        except sqlite3.OperationalError:
            session = con.execute(
                "SELECT id,title,created_at,updated_at FROM sessions WHERE id=?",
                (session_id,),
            ).fetchone()
        if not session:
            return None, []
        if "deleted_at" in session.keys() and session["deleted_at"]:
            return None, []
        messages = con.execute(
            "SELECT id,role,content,capability,created_at FROM messages "
            "WHERE session_id=? AND role IN ('user','assistant') "
            "ORDER BY created_at ASC, id ASC",
            (session_id,),
        ).fetchall()
        return dict(session), [dict(m) for m in messages]
    finally:
        con.close()


def _title(session: dict, messages: list) -> str:
    title = str(session.get("title") or "").strip()
    if title and title.lower() not in {"new conversation", "new chat", "新对话", "未命名会话"}:
        return title[:80]
    for m in messages:
        if m.get("role") == "user":
            first = str(m.get("content") or "").strip().splitlines()
            if first and first[0].strip():
                return ("DeepTutor 会话 · " + first[0].strip())[:80]
    return "DeepTutor 会话"


def _fmt_time(value) -> str:
    try:
        return datetime.fromtimestamp(float(value)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(value or "")


def render_markdown(session: dict, messages: list, session_id: str) -> str:
    title = _title(session, messages)
    updated = _fmt_time(session.get("updated_at") or time.time())
    lines = [
        f"# {title}",
        "",
        f"> DeepTutor 会话 `{session_id}` · 最后更新 {updated}",
        "> 本笔记由个人书库自动同步；在阅读页底部继续提问会回到同一会话，并更新本笔记。",
        "",
    ]
    turn_no = 0
    for m in messages:
        text = str(m.get("content") or "").replace("\r\n", "\n").strip()
        if not text:
            continue
        role = m.get("role")
        if role == "user":
            turn_no += 1
            lines += [f"## 第 {turn_no} 轮", "", "### 提问", "", text, ""]
        elif role == "assistant":
            if turn_no == 0:
                turn_no = 1
                lines += ["## 第 1 轮", ""]
            lines += ["### 回答", "", text, ""]
    if turn_no == 0:
        lines += ["（会话暂无消息）", ""]
    return "\n".join(lines)


def _snapshot_path(session_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", session_id).strip("._") or "session"
    directory = Path(paths.DATA_ROOT) / "snapshots"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"deeptutor_{safe[:120]}.md"


def sync_session(session_id: str):
    """把一条 DeepTutor 会话同步成书架笔记；返回条目信息，失败返回 None。

    同一 session 只维护一条笔记：已存在则原位更新正文与文件，不重复创建。
    """
    session_id = (session_id or "").strip()
    if not session_id:
        return None
    session, messages = _read_session(session_id)
    if not session or not messages:
        return None
    title = _title(session, messages)
    markdown = render_markdown(session, messages, session_id)
    path = _snapshot_path(session_id)
    data = markdown.encode("utf-8")
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass

    with _lock:
        old = _find_note(session_id)
        content = markdown[:MAX_DB_CONTENT]
        if old:
            tags = old.get("tags") or DEFAULT_TAGS
            db.update_item(
                old["id"],
                title=title,
                path=str(path),
                content=content,
                tags=tags,
                source="deeptutor",
                source_url=session_url(session_id),
                fmt="markdown",
                abs_path=str(path),
                size=len(data),
                mtime=path.stat().st_mtime,
            )
            return {"id": old["id"], "title": title, "created": False}
        iid = db.add_item(
            "note", title, "markdown", str(path), content, tags=DEFAULT_TAGS,
            source_url=session_url(session_id), source="deeptutor",
            abs_path=str(path), size=len(data), mtime=path.stat().st_mtime,
        )
        return {"id": iid, "title": title, "created": True}


def sync_all() -> dict:
    """把 DeepTutor 历史会话批量导入书架；返回统计信息。"""
    stats = {"total": 0, "created": 0, "updated": 0, "skipped": 0,
             "items": []}
    for s in list_sessions():
        stats["total"] += 1
        try:
            r = sync_session(s["id"])
        except Exception:
            r = None
        if not r:
            stats["skipped"] += 1
            continue
        if r["created"]:
            stats["created"] += 1
        else:
            stats["updated"] += 1
        stats["items"].append(r)
    return stats