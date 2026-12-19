# -*- coding: utf-8 -*-
"""selfcheck.py — 启动前环境自检。

只使用标准库，第三方依赖缺失时也能正常运行。
用法：venv\\Scripts\\python.exe selfcheck.py
返回码：0 表示核心依赖齐全，1 表示有缺失。
"""
import importlib.util
import socket
import os
import tempfile
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

CORE = [
    ("flask", "Web 框架"),
    ("requests", "HTTP 请求"),
    ("trafilatura", "网页正文提取"),
    ("wechat_article_parser", "公众号解析"),
    ("bs4", "HTML 解析"),
    ("lxml", "HTML/XML 解析"),
    ("markdownify", "HTML 转 Markdown"),
    ("charset_normalizer", "TXT 编码探测"),
    ("mammoth", "DOCX 转 HTML"),
    ("ebooklib", "EPUB 解析"),
    ("fitz", "PDF 渲染（PyMuPDF）"),
    ("PIL", "图片处理（Pillow）"),
    ("openai", "Agent 调用"),
    ("f2", "番茄目录签名"),
]

OPTIONAL = [
    ("pix2tex", "题目公式 OCR", "不装则题图只存档、不识别"),
    ("chromadb", "本地向量检索", "不装则 Agent 降级为关键词检索"),
    ("fastembed", "文本向量模型", "同上"),
]

FILES = [
    ("templates/index.html", "主界面模板"),
    ("templates/reader.html", "阅读页模板"),
    ("static", "静态资源目录"),
]

ok = 0
bad = 0
warn = 0


def has(name):
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


print("=" * 52)
print(" 个人书库 · 环境自检")
print("=" * 52)

# 1. Python 版本
v = sys.version_info
if v >= (3, 9):
    print("[OK]  Python %d.%d.%d" % (v[0], v[1], v[2]))
    ok += 1
else:
    print("[X]   Python %d.%d.%d，需要 3.9 以上" % (v[0], v[1], v[2]))
    bad += 1

# 2. 是否在 venv 里
if "venv" in sys.prefix:
    print("[OK]  运行在虚拟环境 %s" % Path(sys.prefix).name)
    ok += 1
else:
    print("[!]   当前不是项目 venv 里的解释器，依赖可能与项目不一致")
    warn += 1

# 3. 核心依赖
print("\n-- 核心依赖 --")
for name, desc in CORE:
    if has(name):
        print("[OK]  %-22s %s" % (name, desc))
        ok += 1
    else:
        print("[X]   %-22s 缺失（%s）" % (name, desc))
        bad += 1

# 4. 可选依赖
print("\n-- 可选增强 --")
for name, desc, note in OPTIONAL:
    if has(name):
        print("[OK]  %-22s %s" % (name, desc))
        ok += 1
    else:
        print("[--]  %-22s 未安装：%s" % (name, note))
        warn += 1

# 5. 模板与静态资源
print("\n-- 文件 --")
for rel, desc in FILES:
    p = ROOT / rel
    if p.exists():
        print("[OK]  %-22s %s" % (rel, desc))
        ok += 1
    else:
        print("[X]   %-22s 缺失（%s）" % (rel, desc))
        bad += 1

# 6. data 目录可写
print("\n-- 数据 --")
data_dir = ROOT / "data"
try:
    data_dir.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=data_dir) as probe:
        probe.write(b"ok")
    print("[OK]  data/ 可写")
    ok += 1
except Exception as e:
    print("[X]   data/ 不可写：%s" % e)
    bad += 1

db_path = data_dir / "library.db"
if db_path.exists():
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % db_path.as_posix(), uri=True)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(items)")]
        n = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        conn.close()
        print("[OK]  library.db 存在，items 表 %d 列、%d 条记录" % (len(cols), n))
        if len(cols) < 13:
            print("[!]   列数少于 13，旧库会在首次启动时自动补列")
            warn += 1
        ok += 1
    except Exception as e:
        print("[!]   library.db 读取失败：%s" % e)
        warn += 1
else:
    print("[--]  还没有 library.db，首次启动时自动创建")
    warn += 1

# 7. 默认使用启动脚本端口，直接运行 app.py 可指定 PORT。
print("\n-- 端口 --")
try:
    port = int(os.environ.get("PORT", "5077"))
    if not 1 <= port <= 65535:
        raise ValueError
    with socket.socket() as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((os.environ.get("AILIB_HOST", "0.0.0.0"), port))
    print(f"[OK]  {port} 可绑定")
    ok += 1
except ValueError:
    print("[X]   PORT 必须是 1 至 65535 的整数")
    bad += 1
except OSError as exc:
    print(f"[X]   {port} 无法绑定，请检查服务是否已运行。{exc}")
    bad += 1

print("\n" + "-" * 52)
print("通过 %d 项，失败 %d 项，提示 %d 项" % (ok, bad, warn))
print("请先处理上面的失败项。" if bad else "核心环境检查通过。")
sys.exit(1 if bad else 0)
