"""Offline reading desk. Run with Python 3.12, or mount in the full Flask library."""
from __future__ import annotations

import argparse
from contextlib import closing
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


def from_shelf(item, start=None, end=None):
    """保留给脚本的入口。Flask 使用同一取文函数并额外标明副本来源。"""
    from reading import material
    return material(item, start, end)[0]


def register(app):
    from flask import jsonify, request, render_template
    import db
    import reading

    @app.get("/study")
    def study_desk():
        return render_template("study.html", integrated=True)

    @app.get("/api/study/items")
    def study_items():
        # 不查 content、path 或封面。无分页参数时保留原列表接口。
        formats = reading.BOOK_FORMATS
        fields = ",".join("?" for _ in formats)
        where = [f"((type='book' AND fmt IN ({fields})) OR "
                 "(type IN ('link','problem','note') AND fmt!='card'))"]
        args = list(formats)
        if "id" in request.args:
            where.append("id=?")
            args.append(request.args["id"])
        for term in request.args.get("q", "")[:120].lower().split()[:8]:
            where.append("instr(lower(coalesce(title,'') || ' ' || coalesce(file_title,'')"
                         " || ' ' || coalesce(tags,'') || ' ' || coalesce(fmt,'')),?)>0")
            args.append(term)
        clause = " FROM items WHERE " + " AND ".join(where)
        query = "SELECT title, id, fmt" + clause + " ORDER BY created_at DESC, id DESC"
        paged = "limit" in request.args
        with closing(db.conn()) as c:
            if paged:
                limit = min(100, max(1, request.args.get("limit", 40, type=int)))
                offset = min(2**31 - 1, max(0, request.args.get("offset", 0, type=int)))
                total = c.execute("SELECT count(*)" + clause, args).fetchone()[0]
                query += " LIMIT ? OFFSET ?"
                args.extend((limit, offset))
            items = [dict(r) for r in c.execute(query, args)]
        return (jsonify(items=items, total=total) if paged else jsonify(items)), 200, {"Cache-Control":"no-store"}

    @app.get("/api/study/item/<int:iid>")
    def study_source(iid):
        try:
            item = db.get_item(iid)
            pages, source = reading.material(item, request.args.get("start"), request.args.get("end"))
            return jsonify(pages=pages, title=item["title"], id=iid, source=source,
                           kind=item["type"]), 200, {"Cache-Control":"no-store"}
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


def open_desk(port=None):
    """默认端口冲突时另选站点。显式给定端口时绝不悄悄切换。"""
    try:
        return ThreadingHTTPServer(("127.0.0.1", 5088 if port is None else port), LocalDesk)
    except OSError:
        if port is not None:
            raise
        server = ThreadingHTTPServer(("127.0.0.1", 0), LocalDesk)
        print("5088 端口不可用，已改用临时端口。浏览器摘录按端口保存，原摘录请回原站点查看。")
        return server


def check_demo():
    """只检查随包材料，实测回环 HTTP 服务并在退出前关闭。"""
    from http.client import HTTPConnection
    import provenance
    import reproduce

    files = [ROOT / f for f in ASSETS.values()] + [provenance.ROOT / "metrics.json"]
    texts = [provenance.ROOT / "books" / (title + ".txt") for title in provenance.BOOKS]
    missing = [str(p.relative_to(ROOT)) for p in files + texts if not p.is_file() or not p.stat().st_size]
    if missing:
        raise SystemExit("缺少交付文件，请完整解压后重试：" + "、".join(missing))
    print(f"页面资源 {len(ASSETS)} 项，公开语料 {len(texts)} 本。正在本机重训…", flush=True)
    reproduce.main()
    with open_desk(0) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=30)) as conn:
                conn.request("GET", "/study")
                response = conn.getresponse()
                if response.status != 200 or response.read() != (ROOT / ASSETS["/study"]).read_bytes():
                    raise ValueError("研读台首页内容与源码不一致")
                conn.request("POST", "/api/study/identify", json.dumps({"text": "温故而知新"}).encode(),
                             {"Content-Type": "application/json"})
                response = conn.getresponse()
                if response.status != 200 or json.loads(response.read()).get("exact_books") != ["中庸", "论语"]:
                    raise ValueError("双出处核验失败")
        finally:
            server.shutdown()
            worker.join()
    print("PASS  离线研读台、分类实验与双出处核验通过。临时端口已释放。")


def main():
    parser = argparse.ArgumentParser(description="知枢 · 离线研读台")
    parser.add_argument("--port", type=int, help="默认 5088，0 为自动选择")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--check", action="store_true", help="验证页面、语料、实验和原文接口后退出")
    args = parser.parse_args()
    if args.port is not None and not 0 <= args.port <= 65535:
        parser.error("端口范围为 0 至 65535。")
    if args.check:
        try:
            return check_demo()
        except (OSError, ImportError, ValueError) as exc:
            parser.error(f"自检未通过，请检查是否已完整解压、是否允许本机回环访问。{exc}")
    try:
        server = open_desk(args.port)
    except OSError:
        parser.error("此端口不可用，可加 --port 0 自动选择空闲端口。")
    with server:
        url = "http://127.0.0.1:%d/study" % server.server_port
        print("研读台", url, "  按 Ctrl+C 停止。", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
