#!/usr/bin/env python3
"""把 library.db 里的 Windows 绝对路径改写到 Linux 服务器目录。

背景：本地 Windows 版把书籍/笔记路径写成 `C:\\...\\ai-library\\data\\...` 或
`D:\\...\\语料库\\书库\\...`，直接复制 DB 到 Linux 后这些路径找不到文件。
本脚本只改 items.path，不改正文、标签或其它字段；默认 dry-run，加 --apply 才写库，
写库前会在同目录生成 .bak-时间戳 备份。

典型用法（先把数据库和书库文件放到服务器目录）：
  AILIB_DATA=/opt/ai-library/data AILIB_BOOK_DIR=/opt/ai-library/books \
    python deploy/lightweight/migrate_paths.py            # 预览
  ... python deploy/lightweight/migrate_paths.py --apply  # 写入
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

DATA_MARKER = "/ai-library/data/"
BOOK_MARKER = "/语料库/书库/"
WIN_DRIVE = re.compile(r"^[A-Za-z]:/")


def transform(raw: str, data_dir: str, book_dir: str) -> str | None:
    """返回新路径；无需修改返回 None。"""
    if not raw:
        return None
    norm = raw.replace("\\", "/")
    if not WIN_DRIVE.match(norm):
        return None
    if DATA_MARKER in norm:
        rel = norm.split(DATA_MARKER, 1)[1].lstrip("/")
        return str((Path(data_dir) / rel).resolve())
    if BOOK_MARKER in norm:
        rel = norm.split(BOOK_MARKER, 1)[1].lstrip("/")
        return str((Path(book_dir) / rel).resolve())
    return None


def main(argv=None) -> int:
    repo = Path(__file__).resolve().parents[2]
    default_data = Path(os.environ.get("AILIB_DATA") or (repo / "data"))
    ap = argparse.ArgumentParser(description="迁移 library.db 中的旧 Windows 路径")
    ap.add_argument("--db", default=str(default_data / "library.db"))
    ap.add_argument("--data-dir", default=str(default_data))
    ap.add_argument("--book-dir", default=os.environ.get("AILIB_BOOK_DIR") or str(default_data / "library"))
    ap.add_argument("--apply", action="store_true", help="实际写库（默认只预览）")
    args = ap.parse_args(argv)

    db_path = Path(args.db)
    if not db_path.is_file():
        print(f"找不到数据库：{db_path}", file=sys.stderr)
        return 2

    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT id, type, fmt, path FROM items WHERE path IS NOT NULL AND path != ''").fetchall()
    updates = []
    stats = {"scanned": len(rows), "rewrite_data": 0, "rewrite_book": 0,
             "already_posix": 0, "unmapped_windows": 0, "missing_target": 0}
    unmapped_examples = []
    missing_examples = []
    for r in rows:
        p = r["path"]
        norm = p.replace("\\", "/")
        if not WIN_DRIVE.match(norm):
            stats["already_posix"] += 1
            continue
        new = transform(p, args.data_dir, args.book_dir)
        if new is None:
            stats["unmapped_windows"] += 1
            if len(unmapped_examples) < 5:
                unmapped_examples.append((r["id"], norm[:120]))
            continue
        if DATA_MARKER in norm:
            stats["rewrite_data"] += 1
        else:
            stats["rewrite_book"] += 1
        if not Path(new).is_file():
            stats["missing_target"] += 1
            if len(missing_examples) < 5:
                missing_examples.append((r["id"], new))
        if new != p:
            updates.append((new, r["id"]))

    print(f"数据库：{db_path}")
    print(f"data_dir={Path(args.data_dir).resolve()}  book_dir={Path(args.book_dir).resolve()}")
    print("统计：" + ", ".join(f"{k}={v}" for k, v in stats.items()))
    if unmapped_examples:
        print("未映射的 Windows 路径示例（多为旧 Z: 盘或其它自定义目录，需单独处理/重新上传）：")
        for iid, p in unmapped_examples:
            print(f"  #{iid} {p}")
    if missing_examples:
        print("改写后目标文件暂时不存在（文件尚未复制到服务器时正常）：")
        for iid, p in missing_examples:
            print(f"  #{iid} {p}")
    print(f"可更新条目：{len(updates)}")

    if not args.apply:
        print("当前为预览模式，未修改数据库；确认无误后加 --apply 执行。")
        con.close()
        return 0
    if not updates:
        con.close()
        print("没有需要更新的路径。")
        return 0
    backup = db_path.with_name(db_path.name + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    con.close()
    shutil.copy2(db_path, backup)
    con = sqlite3.connect(str(db_path))
    try:
        con.executemany("UPDATE items SET path = ? WHERE id = ?", updates)
        con.commit()
    finally:
        con.close()
    print(f"已更新 {len(updates)} 条路径；备份：{backup}")
    print("提示：建议重启服务，并删除旧的 AILIB_DATA/book_files.json 缓存使其按新书库目录重建。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())