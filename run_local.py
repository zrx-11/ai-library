"""本机运行完整书架。可选 AI 服务不影响基础阅读、存档和辨源。"""
import argparse
import os
from pathlib import Path
import sys
import threading
import webbrowser


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, help="个人书架默认 5077，演示自动选择，0 表示自动选择")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--demo", action="store_true", help="临时载入随包公版书与示例笔记，退出后清理")
    args = parser.parse_args()
    if args.port is None:
        args.port = 0 if args.demo else 5077
    if not 0 <= args.port <= 65535:
        parser.error("端口应在 0 至 65535 之间")
    from contextlib import ExitStack
    from tempfile import TemporaryDirectory

    with ExitStack() as stack:
        if args.demo:
            # 独立站点端口可避免临时条目和常用书架共用浏览器的阅读进度。
            temp = stack.enter_context(TemporaryDirectory(prefix="library-demo-"))
            os.environ.update(AILIB_DATA=temp, AILIB_BOOK_DIR=str(Path(temp) / "library"),
                              AILIB_OBSIDIAN_DIR=str(Path(temp) / "notes"),
                              AILIB_LIGHTWEIGHT="1", AILIB_PASSWORD="", AILIB_REQUIRE_PASSWORD="0")
        os.environ["AILIB_WARMUP"] = "0"
        os.environ["AILIB_HOST"] = "127.0.0.1"
        try:
            from werkzeug.serving import make_server
            import app
            import db
        except ImportError as exc:
            print("缺少依赖。请先运行 python -m pip install -r requirements-library.txt")
            print(exc, file=sys.stderr)
            return 1
        if args.demo:
            import provenance
            from shutil import copyfile
            app.app.config["DEMO_MODE"] = True
            library = Path(temp) / "library"
            library.mkdir(exist_ok=True)
            for title in provenance.BOOKS:
                book = library / (title + ".txt")
                copyfile(provenance.ROOT / "books" / book.name, book)
                db.add_item("book", title, "txt", str(book), tags="公版古籍", source="mount",
                            abs_path=str(book), size=book.stat().st_size)
            demo = "温故而知新，敦厚以崇礼。"
            note = ("# 两本书里都有“温故而知新”\n\n"
                    "> " + demo + " ——《中庸》第 59 行\n\n"
                    "> 子曰：「温故而知新，可以为师矣。」 ——《论语》第 65 行\n\n"
                    "试一试：打开研读台的古文辨源，输入 **温故而知新**，比较两段上下文。")
            dest = Path(temp) / "annotations" / "example.md"
            dest.parent.mkdir(exist_ok=True)
            dest.write_text(note, encoding="utf8")
            db.add_item("note", "同一句话的两处出处", "markdown", str(dest), content=note)
        server = make_server("127.0.0.1", args.port, app.app, threaded=True)
        stack.callback(server.server_close)
        os.environ["PORT"] = str(server.server_port)
        url = f"http://127.0.0.1:{server.server_port}/"
        if args.demo:
            print("临时演示书架，退出后清理服务端数据。浏览器内的摘录保存在当前站点。")
        print("个人书库", url, " 按 Ctrl+C 停止。", flush=True)
        if not args.no_browser:
            threading.Timer(0.3, lambda: webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
