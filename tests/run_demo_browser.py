"""以独立进程核对解压读者实际使用的启动命令，测试结束清理临时目录。"""
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile


if __name__ == "__main__":
    source = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="demo-run-") as work:
        env = dict(os.environ, TEMP=work, TMP=work, TMPDIR=work, PYTHONUTF8='1')
        with subprocess.Popen([sys.executable, "-B", "-X", "utf8", str(source / "run_local.py"),
                               "--demo", "--no-browser"], env=env,
                              stdout=subprocess.PIPE, encoding="utf8") as server:
            try:
                for line in server.stdout:
                    match = re.search(r"http://127\.0\.0\.1:\d+", line)
                    if match:
                        subprocess.run(["node", "--test", str(source / "tests" / "learnharness_plugin.test.cjs")],
                                       env=dict(env, AILIB_TEST_URL=match.group()), check=True, timeout=45)
                        subprocess.run(["node", str(source / "tests" / "demo.browser.cjs"),
                                        match.group()], check=True, timeout=90)
                        break
                else:
                    raise RuntimeError("演示服务器未启动")
            finally:
                if server.poll() is None:
                    server.terminate()
                server.wait(timeout=15)
