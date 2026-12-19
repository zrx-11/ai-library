"""给答复渲染回归提供临时书架与模拟分片，无需配置模型或真实 API。"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

from werkzeug.serving import make_server

src = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(src))


def fake_stream(messages):
    if "模拟中断" in messages[-1]["content"]:
        yield "**局部内容**"
        raise RuntimeError("临时错误")
    yield "**学习"
    yield "路径**\n先读 "
    yield r"$x_"
    yield "1$，再做例题。"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(AILIB_DATA=tmp, AILIB_PASSWORD="", AILIB_WARMUP="0")
        import app
        import db

        app.agent.configured = lambda: True
        app.agent.build_context = lambda _: ("课程", [{"title": "临时讲义", "kind": "note"}])
        app.agent.chat_stream = fake_stream
        note = db.add_item("note", "临时讲义", "markdown", "", content="模拟课堂资料。")
        server = make_server("127.0.0.1", 0, app.app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            subprocess.run(["node", str(src / "tests/answers.browser.cjs"),
                            f"http://127.0.0.1:{server.server_port}", str(note)],
                           check=True, timeout=90)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
