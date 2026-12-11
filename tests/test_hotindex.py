"""热更新队列与文件锁：不载模型、不碰真实索引，用假 job 验证时序。"""

import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag.hotindex import FileLock, HotIndexer, read_hot_status


def _mk(tmp_path, job, **kw):
    return HotIndexer(job, lock_path=tmp_path / "lock", status_path=tmp_path / "status.json", **kw)


def test_submit_runs_job_and_writes_status(tmp_path):
    got = {}

    def job(text_path, book, cat, device):
        got.update(text_path=text_path, book=book, cat=cat, device=device)
        return {"book": book, "chunks": 7}

    hk = _mk(tmp_path, job)
    ok, _ = hk.submit(tmp_path / "a.txt", "甲", "book", "cpu")
    assert ok
    assert hk.wait(5), "job 没跑完"
    st = hk.status()
    assert st["state"] == "done" and st["chunks"] == 7 and st["book"] == "甲"
    assert got["device"] == "cpu" and got["cat"] == "book"
    assert read_hot_status(tmp_path / "status.json")["state"] == "done"


def test_second_submit_rejected_while_running(tmp_path):
    gate = threading.Event()

    def job(*a):
        gate.wait(5)
        return {"chunks": 1}

    hk = _mk(tmp_path, job)
    assert hk.submit(tmp_path / "a.txt")[0]
    ok, msg = hk.submit(tmp_path / "b.txt")
    assert not ok and "等它跑完" in msg
    gate.set()
    assert hk.wait(5)
    assert hk.status()["state"] == "done"


def test_lock_held_by_another_process_fails_fast(tmp_path):
    lock = FileLock(tmp_path / "lock")
    assert lock.acquire()
    ran = []
    hk = _mk(tmp_path, lambda *a: ran.append(1) or {}, lock_timeout=0.3)
    assert hk.submit(tmp_path / "a.txt")[0]
    assert hk.wait(5)
    st = hk.status()
    assert st["state"] == "error" and "占用" in st["error"]
    assert not ran, "拿不到锁就不该跑 job"
    assert (tmp_path / "lock").exists(), "锁是别人持有的，释放时不能删掉"
    lock.release()


def test_stale_lock_is_stolen(tmp_path):
    p = tmp_path / "lock"
    p.write_text("99999 dead", encoding="utf-8")
    old = time.time() - 3600
    os.utime(p, (old, old))
    hk = _mk(tmp_path, lambda *a: {"chunks": 2}, lock_timeout=1.0)
    assert hk.submit(tmp_path / "a.txt")[0]
    assert hk.wait(5)
    assert hk.status()["state"] == "done"
    assert not p.exists(), "抢到锁后跑完要删掉"
