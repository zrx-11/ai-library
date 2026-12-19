"""Offline reading desk. Run with Python 3.12, or mount in the full Flask library."""
from __future__ import annotations

import argparse
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
ASSETS = {"/study": "templates/study.html", **{
    "/static/" + name: "static/" + name for name in
    ("study.css", "study.js", "study_search.js", "study_topics.js", "study_compare.js",
     "study_experiment.css", "study_experiment.js", "hills.svg", "river.svg")
}}
MODEL_LOCK = threading.Lock()
EXPERIMENT_LOCK = threading.Lock()


def run_experiment():
    """一次只运行一组对照。网页只接收随包数据，禁止传入训练路径或私人材料。"""
    if not EXPERIMENT_LOCK.acquire(blocking=False):
        return {"error": "已有实验在运行，请稍后重试。"}, 409
    try:
        import provenance
        from reproduce import equivalent

        result = provenance.classroom_experiment()
        try:
            saved = json.loads((provenance.ROOT / "metrics.json").read_text("utf-8"))
            result["verified"] = equivalent(result["record"], saved)
        except (OSError, ValueError):
            result["verified"] = None
        return result, 200
    except (ImportError, OSError, ValueError, ArithmeticError, IndexError):
        return {"error": "实验未完成，请检查随包古籍和实验源码，重启后再试。"}, 503
    finally:
        EXPERIMENT_LOCK.release()


def identify(data):
    """The model ranks possible books. An overlap alone is not proof of authorship."""
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str) or not 4 <= len(text.strip()) <= 2000:
        return {"error": "请输入 4 至 2000 个字符的古文。"}, 400
    try:
        import provenance
        with MODEL_LOCK:
            result = provenance.predict(text.strip())
        return result, 200
    except ValueError as exc:
        return {"error": str(exc)}, 400
    except (ImportError, OSError):
        return {"error": "未找到本地实验数据，请检查 classics 文件夹和 provenance.py。"}, 503


def from_shelf(item):
    """Only open files for an explicit user choice. Preserve PDF page boundaries."""
    if not item:
        raise ValueError("书目不存在")
    fmt = item.get("fmt")
    kind = item.get("type")
    if kind in {"note", "problem", "link"} and fmt != "card":
        text = item.get("content") or ""
    elif kind == "book" and fmt in {"pdf", "txt", "md", "markdown", "epub", "docx"}:
        path = Path(item["path"])
        if not path.is_file():
            raise ValueError("文件已移动或删除")
        if path.stat().st_size > 80 * 1024 ** 2:
            raise ValueError("文件超过 80 MB，请选取所需章节。")
        if fmt == "pdf":
            import pymupdf
            pages = []
            size = 0
            with pymupdf.open(str(path)) as doc:
                if doc.needs_pass or len(doc) > 600:
                    raise ValueError("请使用已解锁且不超过 600 页的 PDF。")
                for i, page in enumerate(doc):
                    body = page.get_text().strip()
                    size += len(body)
                    if size > 500000:
                        raise ValueError("正文超过 50 万字，请选取所需章节。")
                    if body:
                        pages.append({"page": i+1, "text": body})
            if not pages:
                raise ValueError("没有可提取的文字，请先对扫描件做 OCR。")
            return pages
        import books
        if fmt == "epub":
            text = "\n\n".join(c["text"] for c in books.extract_epub(str(path))[2])
        elif fmt == "docx":
            from bs4 import BeautifulSoup
            text = BeautifulSoup(books.docx_to_html(str(path)), "html.parser").get_text("\n\n")
        else:
            text = books.read_text(str(path),max_chars=500001)
    else:
        raise ValueError("此格式没有可研读的文本。")
    if len(text) > 500000:
        raise ValueError("正文超过 50 万字，请选取所需章节。")
    if not text.strip():
        raise ValueError("没有可提取的正文。")
    return [{"page": 0, "text": text}]


def register(app):
    from flask import jsonify, request, render_template
    import db

    @app.get("/study")
    def study_desk():
        return render_template("study.html", integrated=True)

    @app.get("/api/study/items")
    def study_items():
        formats = {"pdf", "txt", "md", "markdown", "epub", "docx"}
        return jsonify([{"title": r["title"], "id": r["id"], "fmt": r["fmt"]}
                        for r in db.shelf_items()
                        if (r["type"] == "book" and r["fmt"] in formats)
                        or (r["type"] in ("link", "problem", "note") and r["fmt"] != "card")])

    @app.get("/api/study/item/<int:iid>")
    def study_source(iid):
        try:
            item = db.get_item(iid)
            return jsonify(pages=from_shelf(item), title=item["title"], id=iid)
        except ValueError as exc:
            return jsonify(error=str(exc)), 422
        except Exception:
            app.logger.exception("研读台读取失败")
            return jsonify(error="文件读取失败，请检查原文格式。"), 422

    @app.post("/api/study/identify")
    def study_identify():
        data, status = identify(request.get_json(silent=True))
        return jsonify(data), status

    @app.post("/api/study/experiment")
    def study_experiment():
        if request.mimetype != "application/json":
            return jsonify(error="请从辨源实验页面运行。"), 415
        data, status = run_experiment()
        return jsonify(data), status, {"Cache-Control": "no-store"}


class LocalDesk(BaseHTTPRequestHandler):
    """Standalone mode exposes the desk assets and inference only, on loopback."""
    def send(self, data, mime="application/json", status=200):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/study/items":
            return self.send([])
        if path == "/":
            path = "/study"
        if path not in ASSETS:
            return self.send_error(404)
        asset = ROOT / ASSETS[path]
        mime = {".js":"text/javascript",".css":"text/css",".html":"text/html",".svg":"image/svg+xml"}
        self.send(asset.read_bytes(), mime[asset.suffix])

    def do_POST(self):
        if self.path == "/api/study/experiment":
            if self.headers.get_content_type() != "application/json":
                return self.send({"error": "请从辨源实验页面运行。"}, status=415)
            result, status = run_experiment()
            return self.send(result, status=status)
        if self.path != "/api/study/identify":
            return self.send_error(404)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 32768:
                raise ValueError
            payload = json.loads(self.rfile.read(n))
        except (ValueError, UnicodeError):
            return self.send({"error":"输入格式有误"}, status=400)
        result, status = identify(payload)
        self.send(result, status=status)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="知枢 · 离线研读台")
    parser.add_argument("--port", type=int, default=5088)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), LocalDesk) as server:
        url = "http://127.0.0.1:%d/study" % server.server_port
        print("研读台", url, "  按 Ctrl+C 停止。", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
