"""在临时书架或独立服务上启动研读台浏览器回归。"""
import argparse
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))


def make_demo(root, suite):
    from werkzeug.serving import make_server
    import app
    import db
    import pymupdf

    path = Path(root) / "demo.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.new_page().insert_text((60, 70), "Green evidence on physical page two")
        for _ in range(3):
            doc.new_page()
        doc.save(path)
    if suite == "reading_flow.browser.cjs":
        db.add_item("book", "课程讲义 · 证据与页码", "pdf", str(path),
                    file_title="PageLocator", tags="材料核对")
        path = Path(root) / "习题.md"
        path.write_text("# 什么叫交叉验证？\n\n把数据分成 $k$ 份，轮流留出其中一份作为验证集。"
                        "每轮只用训练集拟合参数，避免验证数据影响训练。\n\n"
                        "| 步骤 | 核对要点 |\n| --- | --- |\n| 划分 | 样本相互独立 |\n"
                        "| 评价 | 汇总各轮验证结果 |\n\n![外部示例](https://example.org/pic.png)",
                        encoding="utf-8")
        db.add_item("book", "机器学习 · 交叉验证", "md", str(path))
        for n in range(42):
            db.add_item("note", "复习记录 %02d" % (n+1), "markdown", "", content="待复习")
    else:
        db.add_item("book", "Demo PDF", "pdf", str(path))
    if suite == "book_titles.browser.cjs":
        import book_files
        import corpus_shelf
        book_files.BOOK_DIR = Path(root) / "library"
        folder = book_files.BOOK_DIR / "11_课程讲义"
        folder.mkdir(parents=True)
        path = folder / ("a" * 32 + "_MIT18_905F16_lec3.pdf")
        with pymupdf.open() as doc:
            doc.new_page()
            doc.new_page().insert_text((60, 70), "Lecture three, page two")
            doc.set_metadata({"title": "Algebraic Topology I: Lecture 3 Categories, Functors, Natural Transformations"})
            doc.save(path)
        db.add_item("book", path.stem, "pdf", str(path), source="mount",
                    abs_path=str(path), tags=folder.name)
        corpus_shelf.import_corpus()
    if suite == "study_experiment.browser.cjs":
        for title in ("古文观止", "唐诗三百首", "论语", "古代文学选读", "诗经", "文心雕龙", "中国文学史"):
            text = Path(root) / (title + ".txt")
            text.write_text("研读台的临时演示书目。", encoding="utf8")
            db.add_item("book", title, "txt", str(text))
    return make_server("127.0.0.1", 0, app.app, threaded=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("mini", "full"), default="mini", nargs="?")
    parser.add_argument("suite", choices=("study_experiment.browser.cjs", "study_compare.browser.cjs",
                                          "book_titles.browser.cjs", "reading_flow.browser.cjs"),
                        default="study_experiment.browser.cjs", nargs="?")
    args = parser.parse_args()
    if args.suite in ("book_titles.browser.cjs", "reading_flow.browser.cjs") and args.mode != "full":
        parser.error("书架测试需要 full 模式")
    with tempfile.TemporaryDirectory(prefix="study-test-") as tmp:
        os.environ.update(AILIB_DATA=tmp, AILIB_BOOK_DIR=str(Path(tmp) / "library"),
                          AILIB_WARMUP="0", AILIB_PASSWORD="", AILIB_REQUIRE_PASSWORD="0",
                          AILIB_LIGHTWEIGHT="0")
        import study
        server = (make_demo(tmp, args.suite) if args.mode == "full" else
                  ThreadingHTTPServer(("127.0.0.1", 0), study.LocalDesk))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            subprocess.run(["node", str(SOURCE / "tests" / args.suite),
                            f"http://127.0.0.1:{server.server_port}", args.mode],
                           check=True, timeout=150)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    main()
