"""db.py — 个人书库数据库（SQLite，零配置）
借鉴 ArchiveBox/Karakeep 的「统一条目 + 标签」数据模型：
所有内容（本地书 / 链接 / 题目）都存入一张 items 表，用 type 区分。"""
import sys
import sqlite3
from pathlib import Path

import paths

# 数据目录统一由 paths 解析（本地 ./data，云端 AILIB_DATA）
DATA = paths.DATA_ROOT
DB = DATA / "library.db"


def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    c = conn()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS items(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type TEXT NOT NULL,          -- book / link / problem
        title TEXT,
        file_title TEXT,             -- 自动换题名时保留旧名，供检索和续读
        title_manual INTEGER DEFAULT 0,
        fmt TEXT,                    -- epub / pdf / cbz / html / markdown / card / problem
        path TEXT,                   -- 本地文件路径（book/link 快照/problem）或 URL（card）
        content TEXT,                -- 正文 Markdown / OCR 出的 LaTeX
        tags TEXT DEFAULT '',
        source_url TEXT,             -- 原文 URL（跳转原文按钮用）
        source TEXT DEFAULT 'upload', -- upload=本地上传 / mount=文件夹挂载
        abs_path TEXT,               -- 文件绝对路径（挂载去重/存在性检查用）
        size INTEGER DEFAULT 0,
        mtime REAL DEFAULT 0,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS settings(
        key TEXT PRIMARY KEY,
        value TEXT
    );
    CREATE TABLE IF NOT EXISTS categories(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS category_items(
        item_id INTEGER NOT NULL,
        category_id INTEGER NOT NULL,
        PRIMARY KEY(item_id, category_id)
    );
    """)
    # 兼容旧库：补缺失列
    cols = [r[1] for r in c.execute("PRAGMA table_info(items)")]
    for col, ddl in [("file_title", "ALTER TABLE items ADD COLUMN file_title TEXT"),
                     ("title_manual", "ALTER TABLE items ADD COLUMN title_manual INTEGER DEFAULT 0"),
                     ("source_url", "ALTER TABLE items ADD COLUMN source_url TEXT"),
                     ("source", "ALTER TABLE items ADD COLUMN source TEXT DEFAULT 'upload'"),
                     ("abs_path", "ALTER TABLE items ADD COLUMN abs_path TEXT"),
                     ("size", "ALTER TABLE items ADD COLUMN size INTEGER DEFAULT 0"),
                     ("mtime", "ALTER TABLE items ADD COLUMN mtime REAL DEFAULT 0")]:
        if col not in cols:
            c.execute(ddl)
    c.commit()
    c.close()


# ---------- items ----------
def add_item(type_, title, fmt, path, content="", tags="", source_url="",
             source="upload", abs_path=None, size=0, mtime=0, file_title=None):
    c = conn()
    cur = c.execute(
        "INSERT INTO items(type,title,fmt,path,content,tags,source_url,source,abs_path,size,mtime,file_title) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (type_, title, fmt, path, content, tags, source_url, source, abs_path, size, mtime, file_title))
    c.commit()
    c.close()
    return cur.lastrowid


def update_item_content(iid, content):
    """更新条目的 content 字段（如微信读书富信息 JSON）"""
    c = conn()
    c.execute("UPDATE items SET content=? WHERE id=?", (content, iid))
    c.commit()
    c.close()


def find_by_abs_path(abs_path):
    """挂载去重：同一绝对路径只入库一次 → 返回 id 或 None"""
    c = conn()
    row = c.execute("SELECT id FROM items WHERE abs_path=? LIMIT 1", (abs_path,)).fetchone()
    c.close()
    return row["id"] if row else None


# ---------- 合集（自定义分类，支持拖书入合集） ----------
def list_categories():
    c = conn()
    rows = c.execute(
        "SELECT c.id, c.name, c.created_at, COUNT(ci.item_id) AS cnt "
        "FROM categories c LEFT JOIN category_items ci ON ci.category_id=c.id "
        "GROUP BY c.id ORDER BY c.created_at").fetchall()
    c.close()
    return [dict(r) for r in rows]


def add_category(name):
    c = conn()
    cur = c.execute("INSERT INTO categories(name) VALUES(?)", (name,))
    c.commit()
    c.close()
    return cur.lastrowid


def delete_category(cid):
    c = conn()
    c.execute("DELETE FROM categories WHERE id=?", (cid,))
    c.execute("DELETE FROM category_items WHERE category_id=?", (cid,))
    c.commit()
    c.close()


def category_items(cid):
    c = conn()
    rows = c.execute(
        "SELECT i.* FROM items i JOIN category_items ci ON ci.item_id=i.id "
        "WHERE ci.category_id=? ORDER BY ci.rowid DESC", (cid,)).fetchall()
    c.close()
    return [dict(r) for r in rows]


def add_to_category(item_id, category_id):
    c = conn()
    try:
        c.execute("INSERT OR IGNORE INTO category_items(item_id,category_id) VALUES(?,?)",
                  (item_id, category_id))
        c.commit()
    finally:
        c.close()


def remove_from_category(item_id, category_id):
    c = conn()
    c.execute("DELETE FROM category_items WHERE item_id=? AND category_id=?",
              (item_id, category_id))
    c.commit()
    c.close()


def get_item(iid):
    c = conn()
    row = c.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    c.close()
    return dict(row) if row else None


def shelf_items():
    """首页仅需书目、笔记与题目内容，以及微信读书的封面元数据。"""
    c = conn()
    try:
        rows = c.execute("""
            SELECT id, type, title, file_title, fmt, tags, created_at,
                   CASE WHEN type = 'book' THEN COALESCE(NULLIF(abs_path, ''), path) END AS local_path,
                   CASE WHEN type = 'link' AND tags != '微信读书' AND fmt = 'card'
                        THEN substr(content, 1, 5) IN ('bvid:', 'vurl:', 'imgs:') END AS has_media,
                   CASE WHEN type = 'link' AND fmt = 'markdown' THEN substr(content, 1, 240) END AS excerpt,
                   CASE WHEN type IN ('note','problem') OR tags = '微信读书' THEN content END AS content
            FROM items ORDER BY created_at DESC, id DESC
        """).fetchall()
        return [dict(r) for r in rows]
    finally:
        c.close()


def list_items(type_=None):
    c = conn()
    if type_:
        rows = c.execute(
            "SELECT * FROM items WHERE type=? ORDER BY created_at DESC, id DESC", (type_,)).fetchall()
    else:
        rows = c.execute("SELECT * FROM items ORDER BY created_at DESC, id DESC").fetchall()
    c.close()
    return [dict(r) for r in rows]


def refresh_title(iid, previous, title, stem, connection=None):
    """仅在读取标题期间用户没有改名时回填，可复用导入事务。"""
    c = connection or conn()
    try:
        row = c.execute(
            "UPDATE items SET title=?, file_title=? WHERE id=? AND title IS ? "
            "AND title_manual=0 AND type='book' AND source='mount' AND fmt='pdf'",
            (title, stem, iid, previous))
        if connection is None:
            c.commit()
        return row.rowcount
    finally:
        if connection is None:
            c.close()


def update_item(iid, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    c = conn()
    c.execute(f"UPDATE items SET {cols} WHERE id=?", (*fields.values(), iid))
    c.commit()
    c.close()


def delete_item(iid):
    c = conn()
    c.execute("DELETE FROM items WHERE id=?", (iid,))
    c.commit()
    c.close()


# ---------- settings（存用户自己的 API Key / base_url / 模型名） ----------
def get_setting(key, default=None):
    c = conn()
    row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    c.close()
    return row["value"] if row else default


def set_setting(key, value):
    c = conn()
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, value))
    c.commit()
    c.close()


if __name__ == "__main__":
    init_db()
    print("数据库已初始化:", DB)
