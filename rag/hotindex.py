"""索引热更新：上传一本新书 → 后台追加进索引 → 把内存里的 Searcher 换掉。

为什么单独一层：
- `rag.incremental` 只管“文件层面”的五处追加，不关心谁触发、服务还在不在跑；
- 服务进程里的 Searcher 是启动时一次性读进内存的，磁盘追加完它并不知道；
- 这两件事之间需要一个串行入口：同一时刻只允许一本入库（文件锁），
  入库完再重建一个 Searcher 并热切换，期间旧索引继续服务。

边界：txt / md 直接入库；PDF / EPUB 先经 `rag/extract.py` 抽成 txt，
再走同一条增量流水线。扫描件没有文字层会报错，不做 OCR。
细节见 `docs/实验记录/14_上传即入库.md` 与 `15_PDF上传即入库.md`。
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
IDX = DATA / "index_v2"
DEFAULT_LOCK = IDX / ".incremental.lock"
DEFAULT_STATUS = IDX / "hotindex_status.json"

# 锁文件超过这个时长没动，视为进程被强杀留下的死锁，允许抢占。
STALE_SEC = 1800.0


class FileLock:
    """跨平台的最小文件锁：O_CREAT|O_EXCL 建文件，删文件即释放。

    不用 msvcrt/fcntl 是因为两边 API 不一样，而这个场景只需要“同一时刻
    只有一个人写索引”，排他建文件足够；死锁靠 mtime 过期兜底。
    """

    def __init__(self, path=DEFAULT_LOCK):
        self.path = Path(path)
        self.held = False

    def acquire(self, timeout=0.0):
        end = time.time() + max(0.0, timeout)
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR)
                os.write(fd, ("%d %s" % (os.getpid(), time.strftime("%Y-%m-%d %H:%M:%S"))).encode("utf-8"))
                os.close(fd)
                self.held = True
                return True
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > STALE_SEC:
                        self.path.unlink(missing_ok=True)
                        continue
                except FileNotFoundError:
                    continue
                if time.time() >= end:
                    return False
                time.sleep(0.2)

    def release(self):
        if self.held:
            try:
                self.path.unlink(missing_ok=True)
            finally:
                self.held = False


def _write_status(path, st):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def read_hot_status(path=DEFAULT_STATUS):
    p = Path(path)
    if not p.exists():
        return {"state": "idle"}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"state": "idle", "error": "status 文件读不出来"}


class HotIndexer:
    """单工作线程 + 单槽队列。submit 不阻塞请求，status 可轮询。

    job(text_path, book, cat, device) -> dict  由调用方注入（生产是 incremental.add_book）；
    on_done(result, seconds)                    入库成功后的回调（生产里重建 Searcher）。
    """

    def __init__(self, job, on_done=None, lock_path=DEFAULT_LOCK,
                 status_path=DEFAULT_STATUS, name="hotindex", lock_timeout=30.0):
        self.job = job
        self.lock_timeout = lock_timeout
        self.on_done = on_done
        self.lock_path = Path(lock_path)
        self.status_path = Path(status_path)
        self.name = name
        self._q = queue.Queue()
        self._idle = threading.Event()
        self._idle.set()
        self._st = {"state": "idle", "book": "", "chunks": 0, "seconds": 0.0,
                    "stage": "", "error": "", "updated": time.time()}
        self._t = threading.Thread(target=self._loop, name=name, daemon=True)
        self._t.start()

    # ---------- 对外 ----------
    def submit(self, text_path, book="", cat="", device="cuda"):
        if not self._idle.is_set():
            return False, "已有一本在入库，等它跑完"
        self._idle.clear()
        self._st.update(state="queued", book=book or Path(text_path).stem,
                        stage="排队", error="", updated=time.time())
        _write_status(self.status_path, self._st)
        self._q.put({"text_path": str(text_path), "book": book, "cat": cat, "device": device})
        return True, "已入队"

    def status(self):
        st = dict(self._st)
        st["busy"] = not self._idle.is_set()
        st["lock"] = self.lock_path.exists()
        return st

    def wait(self, timeout=600):
        return self._idle.wait(timeout)

    # ---------- 内部 ----------
    def _loop(self):
        while True:
            job = self._q.get()
            if job is None:
                return
            lock = FileLock(self.lock_path)
            t0 = time.time()
            self._st.update(state="running", stage="等锁", updated=t0)
            _write_status(self.status_path, self._st)
            try:
                if not lock.acquire(timeout=self.lock_timeout):
                    raise RuntimeError("索引被另一个进程占用（手工 incremental / 另一个服务实例）")
                self._st.update(stage="追加五处产物", updated=time.time())
                _write_status(self.status_path, self._st)
                res = self.job(job["text_path"], job["book"], job["cat"], job["device"]) or {}
                sec = round(time.time() - t0, 1)
                # 先把“正在切换”落盘，切换完成后才写 done：外部轮询看到 done
                # 就一定已经能在内存索引里搜到新书，不会抢在切换前查询。
                self._st.update(state="running", stage="切换内存索引", seconds=sec,
                                chunks=int(res.get("chunks", 0)),
                                book=res.get("book", job["book"]),
                                extract=res.get("extract") or {},
                                updated=time.time())
                _write_status(self.status_path, self._st)
                if self.on_done is not None:
                    try:
                        self.on_done(res, sec)
                    except Exception as e:
                        self._st.update(state="error", stage="切换失败",
                                        error="入库成功但热切换失败：%s" % e, updated=time.time())
                        _write_status(self.status_path, self._st)
                        raise
                self._st.update(state="done", stage="已切换", updated=time.time())
                _write_status(self.status_path, self._st)
            except Exception as e:
                self._st.update(state="error", stage="失败", error=str(e),
                                seconds=round(time.time() - t0, 1), updated=time.time())
                _write_status(self.status_path, self._st)
                traceback.print_exc()
            finally:
                lock.release()
                self._idle.set()


# ---------- 生产侧的两个默认实现 ----------
def default_job(text_path, book="", cat="", device="cuda"):
    """生产实现：另起一个进程跑 `rag.incremental add`。

    不放服务进程里跑，是因为追加 lexical.pkl 要把 20 多万条词项反序列化再序列化，
    服务本身已经占 4.4 GB，同进程做这一步会 MemoryError（实测过，见
    docs/实验记录/14_上传即入库.md）。子进程跑完退出，内存立刻还给系统；
    文件锁保证同一时刻只有一个子进程在写。
    """
    import subprocess
    import sys

    from .extract import to_text

    source = str(text_path)
    text_path, info = to_text(text_path)
    if info.get("seconds"):
        print("[hot] 抽取 %s：%s 页 / %d 字 / %.1fs -> %s"
              % (Path(source).name, info.get("pages"), info.get("chars"),
                 info.get("seconds"), text_path), flush=True)

    cmd = [sys.executable, "-m", "rag.incremental", "add", "--text", str(text_path),
           "--device", device]
    if book:
        cmd += ["--book", book]
    if cat:
        cmd += ["--cat", cat]
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-4:]
        raise RuntimeError("incremental 子进程退出码 %d：%s" % (r.returncode, " / ".join(tail)))
    out = {"book": book, "chunks": 0, "seconds": 0.0}
    man = IDX / "incremental_manifest.json"
    if man.exists():
        j = json.loads(man.read_text(encoding="utf-8"))
        last = (j.get("batches") or [{}])[-1]
        names = last.get("book")
        out.update(book=(names[0] if isinstance(names, list) and names else book),
                   chunks=last.get("chunks", 0), seconds=last.get("seconds", 0.0),
                   prev_n=last.get("prev_n", 0), new_n=last.get("new_n", 0))
    out.update(source=source, extract=info)
    return out


def main(argv=None):
    import argparse
    from .incremental import read_status

    ap = argparse.ArgumentParser(description="索引热更新（单本）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status", help="看热更新状态与五处产物条数")
    s.add_argument("--status", default=str(DEFAULT_STATUS))
    a = sub.add_parser("add", help="追加一本 txt/md/pdf/epub，并重建 Searcher 计时")
    a.add_argument("--text", required=True)
    a.add_argument("--book", default="")
    a.add_argument("--cat", default="")
    a.add_argument("--device", default="cuda")
    args = ap.parse_args(argv)

    if args.cmd == "status":
        st = read_hot_status(args.status)
        for k in ("state", "book", "chunks", "seconds", "stage", "error"):
            print("%-8s %s" % (k, st.get(k, "")))
        rs = read_status()
        print("产物     " + " ".join("%s=%d" % (k, rs[k]) for k in ("meta", "dense", "faiss", "lexical", "texts", "bm25")))
        print("一致" if rs["consistent"] else "不一致（有产物没写完）")
        return 0

    t0 = time.time()
    res = default_job(args.text, args.book, args.cat, args.device)
    print("[hot] 入库 %.1fs，%d 块" % (time.time() - t0, res["chunks"]))

    from rag.search import Searcher
    from rag import config as rc
    t1 = time.time()
    s = Searcher(index_dir=str(rc.INDEX_V2), drop_dup_books=True, load_bm25=True)
    s.dense = None
    print("[hot] 重建 Searcher %.1fs，ntotal=%d" % (time.time() - t1, s.index.ntotal))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
