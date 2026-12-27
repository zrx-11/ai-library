"""portable_server.py — 便携版（Windows EXE / Android 内嵌环境）统一启动入口。

只依赖轻量依赖（requirements-library.txt + openai 可选），不加载 OCR / 向量模型。
行为：
- 数据目录优先使用 exe（或项目）同目录的 data/，不可写时 Windows 回退到
  %LOCALAPPDATA%\\ZhishuLibrary\\data；
- 首次启动把 classics/books 的 13 本公版古籍写入书架，之后不再重复播种；
- 自动选择 5077（被占用时改用空闲端口），并可通过 AILIB_PORT_FILE 告知外层启动器；
- Windows 下自动打开默认浏览器；关闭控制台窗口即停止服务。
"""
from __future__ import annotations

import os
import shutil
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path


APP_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _resolve_data_dir() -> Path:
    env_dir = (os.environ.get("AILIB_DATA") or "").strip()
    if env_dir:
        return Path(env_dir)
    if getattr(sys, "frozen", False):
        portable = Path(sys.executable).resolve().parent / "data"
        if _writable_dir(portable):
            return portable
        fallback = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ZhishuLibrary" / "data"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback
    local = Path(__file__).resolve().parent / "data"
    return local


def _configure_env() -> Path:
    data_dir = _resolve_data_dir()
    os.environ.setdefault("AILIB_DATA", str(data_dir))
    os.environ.setdefault("AILIB_LIGHTWEIGHT", "1")
    os.environ.setdefault("AILIB_WARMUP", "0")
    os.environ.setdefault("AILIB_HOST", "127.0.0.1")
    # Windows 便携 EXE 双击即自动打开浏览器；Android 外层启动器会显式传 0。
    os.environ.setdefault("AILIB_OPEN_BROWSER", "1" if getattr(sys, "frozen", False) else "0")
    os.environ.pop("AILIB_PASSWORD", None)
    os.environ["AILIB_REQUIRE_PASSWORD"] = "0"
    return data_dir


def _seed_classics(data_dir: Path) -> None:
    """启动时补齐缺失的公版古籍示例，避免首次/旧版升级后书架为空。

    旧版 v1 rootfs 里的古籍文件名曾出现编码乱码，导致首次播种为 0 本且留下
    「已播种」标记；这里不再只看标记，而是逐本核对书架里是否已有对应书名。
    """
    marker = data_dir / ".classics_seeded"
    books_dir = APP_ROOT / "classics" / "books"
    if not books_dir.is_dir():
        return

    import db
    from provenance import BOOKS

    dest_dir = data_dir / "books"
    dest_dir.mkdir(parents=True, exist_ok=True)
    c = db.conn()
    try:
        existing = {r[0] for r in c.execute("SELECT title FROM items WHERE type='book'")}
    finally:
        c.close()
    added = 0
    for title in BOOKS:
        src = books_dir / f"{title}.txt"
        if not src.is_file():
            continue
        dest = dest_dir / f"classics_{title}.txt"
        if not dest.exists():
            shutil.copy2(src, dest)
        if title not in existing:
            db.add_item(
                "book", title, "txt", str(dest),
                tags="公版古籍", source="mount", abs_path=str(dest),
                size=dest.stat().st_size,
            )
            added += 1
    try:
        marker.write_text(f"seeded {added}\n", encoding="utf-8")
    except OSError:
        pass


def _pick_port(host: str, preferred: int) -> int:
    for port in (preferred, 0):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, port))
            return int(s.getsockname()[1])
        except OSError:
            continue
        finally:
            s.close()
    return 0


def _write_port_file(port: int) -> None:
    port_file = (os.environ.get("AILIB_PORT_FILE") or "").strip()
    if not port_file:
        return
    try:
        p = Path(port_file)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(str(port), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def main() -> int:
    data_dir = _configure_env()
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW("知枢个人书库 · 关闭本窗口即停止")
        except Exception:
            pass

    host = os.environ.get("AILIB_HOST", "127.0.0.1")
    preferred = int(os.environ.get("AILIB_PORT") or 5077)

    try:
        from werkzeug.serving import make_server
        import app
        import db
    except Exception as exc:
        print("[错误] 启动失败：", type(exc).__name__, exc, flush=True)
        import traceback
        traceback.print_exc()
        return 1

    try:
        _seed_classics(data_dir)
    except Exception as exc:
        print("[提示] 示例古籍播种失败（不影响使用）：", exc, flush=True)

    server = None
    last_err = None
    for _ in range(3):
        port = _pick_port(host, preferred)
        try:
            server = make_server(host, port, app.app, threaded=True)
            break
        except OSError as exc:
            last_err = exc
            time.sleep(0.4)
    if server is None:
        print("[错误] 端口绑定失败：", last_err, flush=True)
        return 2

    port = server.server_port
    _write_port_file(port)
    url = f"http://127.0.0.1:{port}/"

    # 后台预热 openai SDK 与已保存 API 客户端，降低首次问答的冷启动延迟。
    def _warm():
        try:
            import agent
            agent.warmup()
        except Exception:
            pass
    threading.Thread(target=_warm, daemon=True).start()

    print("=" * 52, flush=True)
    print("知枢 · 个人书库 便携版已启动", flush=True)
    print(f"  本机访问：{url}", flush=True)
    print(f"  数据目录：{data_dir}", flush=True)
    print("  关闭本窗口（或按 Ctrl+C）即停止服务。", flush=True)
    print("=" * 52, flush=True)

    if os.environ.get("AILIB_OPEN_BROWSER", "0") == "1":
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            server.server_close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())