"""在临时书架创建自编示例，验证链接迁移、笔记副本和本地预览。"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    with tempfile.TemporaryDirectory(prefix="archive-demo-") as tmp:
        root = Path(tmp)
        os.environ.update(AILIB_DATA=tmp, AILIB_BOOK_DIR=str(root / 'library'),
                          AILIB_WARMUP="0", AILIB_PASSWORD="")
        import app
        import db

        title = "同一句话，怎样核对两个出处？"
        paragraph = """有些句子出现在多本书中。以 **温故而知新** 为例，只记得这五个字时，应先查两处上下文。

## 对照两处原文

> 温故而知新，敦厚以崇礼。 ——《中庸》，第 59 行

> 子曰：「温故而知新，可以为师矣。」 ——《论语》，第 65 行

## 引用时保留什么

1. 先记下书名与所在行，再抄录完整句子。
2. 对照前后文，判断哪一处更合适。
3. 写出自己的解释，并附上原文位置。

行号按本项目随附简体文本计算。本文是本地演示文章。"""
        snapshot = root / "snapshots" / "reading.md"
        snapshot.parent.mkdir(exist_ok=True)
        snapshot.write_text("# " + title + "\n\n" + paragraph, encoding="utf8")
        article = db.add_item("link", title, "markdown", str(root / "old" / "snapshots" / snapshot.name),
                              content=paragraph, source_url="https://example.org/reading")
        note = db.add_item("note", "读书笔记 · 从候选回到原句", "markdown", "",
                           content="## 为什么要多看一行？\n\n检索可以找出相同的字，解释还要看上下文。"
                           "\n\n- 《论语》此处接“可以为师矣”。\n- 《中庸》接“敦厚以崇礼”。")
        db.add_item("link", "拓展阅读 · 课程资源导航", "card", "",
                    source_url="https://example.org/resources")
        server = make_server("127.0.0.1", 0, app.app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            subprocess.run(["node", str(ROOT / "tests/archives.browser.cjs"),
                            f"http://127.0.0.1:{server.server_port}", str(article), str(note)],
                           check=True, timeout=90)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    main()
