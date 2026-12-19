# -*- coding: utf-8 -*-
"""分别计时：import app、chromadb、fastembed、fitz、torch。"""
import os
import subprocess
import time

PY = r"C:\Users\<user>\Desktop\ai-library\venv\Scripts\python.exe"
CASES = [
    ("import app", "import app"),
    ("import chromadb", "import chromadb"),
    ("import fastembed", "import fastembed"),
    ("import fitz", "import fitz"),
    ("import torch", "import torch"),
    ("import app (again)", "import app"),
]
DIRS = [
    ("干净目录", os.path.join(os.environ["TEMP"], "ailib_pack_test")),
    ("项目目录", r"C:\Users\<user>\Desktop\ai-library"),
]

for label, wd in DIRS:
    print("=" * 46)
    print(label)
    for name, code in CASES:
        t = time.time()
        r = subprocess.run([PY, "-c", code], cwd=wd, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=600)
        dt = time.time() - t
        status = "OK" if r.returncode == 0 else "FAIL rc=%d" % r.returncode
        print("  %-18s %6.2fs  %s" % (name, dt, status))
        if r.returncode != 0:
            err = (r.stderr or "").strip().splitlines()
            print("      " + (err[-1] if err else "(no stderr)"))
