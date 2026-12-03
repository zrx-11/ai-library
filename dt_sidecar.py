"""ai-library 用的 DeepTutor 会话进程。

由 `/api/ask_stream` 按需拉起，不是常驻服务，也不监听端口：

1. 一次 `import`，之后每轮问答只付 LLM + 检索的时间；
2. 多轮共用同一个 session，上下文不断；
3. 空闲超过 `AILIB_SIDECAR_IDLE` 秒自己退出，Flask 退出时也会被一起关掉。

stdin 收 JSON 行（`{"q": ..., "kb": ..., "session": ...}`），
stdout 回 NDJSON：DeepTutor 的 turn 事件原样转发，控制事件用 `{"__ailib": ...}` 区分。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _reader(q):
    try:
        for line in sys.stdin:
            q.put(line)
    except Exception:
        pass
    q.put(None)


async def _serve():
    from deeptutor.app import DeepTutorApp, TurnRequest

    try:
        from deeptutor_cli.common import _ask_user_payload
    except Exception:
        def _ask_user_payload(item):
            return None

    app = DeepTutorApp(workspace_id=os.environ.get("AILIB_DT_WORKSPACE") or None)
    idle = float(os.environ.get("AILIB_SIDECAR_IDLE", "360"))
    _emit({"__ailib": "ready", "pid": os.getpid()})

    loop = asyncio.get_running_loop()
    inbox = asyncio.Queue()

    def _pump():
        # 读线程只负责把行丢进 asyncio 队列；它阻塞在 stdin，
        # 但因为是 daemon，asyncio.run 收尾时不会等它。
        try:
            for line in sys.stdin:
                loop.call_soon_threadsafe(inbox.put_nowait, line)
        except Exception:
            pass
        loop.call_soon_threadsafe(inbox.put_nowait, None)

    threading.Thread(target=_pump, daemon=True).start()

    while True:
        try:
            line = await asyncio.wait_for(inbox.get(), timeout=idle)
        except asyncio.TimeoutError:
            _emit({"__ailib": "idle_exit"})
            return
        if line is None:
            return
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            req = json.loads(line)
        except Exception:
            _emit({"__ailib": "error", "msg": "请求不是合法 JSON"})
            continue
        if req.get("__ailib") == "shutdown":
            return

        text = (req.get("q") or "").strip()
        if not text:
            _emit({"__ailib": "error", "msg": "问题为空"})
            continue
        kb = req.get("kb") or []
        if isinstance(kb, str):
            kb = [kb]
        sid = (req.get("session") or "").strip() or None
        t0 = time.time()
        try:
            session, turn = await app.start_turn(TurnRequest(
                content=text,
                capability="chat",
                session_id=sid,
                tools=[],
                knowledge_bases=list(kb),
                language=req.get("language") or "zh",
                config={},
                notebook_references=[],
                history_references=[],
            ))
            sid_out = str(session.get("id") or sid or "")
            _emit({"__ailib": "sid", "session": sid_out})
            async for item in app.stream_turn(turn["id"]):
                _emit(item)
                try:
                    if _ask_user_payload(item) is not None:
                        await app.submit_user_reply(turn["id"], text="")
                except Exception:
                    pass
            _emit({"__ailib": "turn_end", "session": sid_out,
                   "ms": int((time.time() - t0) * 1000)})
        except Exception as exc:
            _emit({"__ailib": "error", "msg": f"{type(exc).__name__}: {exc}"})


def main():
    try:
        asyncio.run(_serve())
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        _emit({"__ailib": "error", "msg": f"{type(exc).__name__}: {exc}"})
        raise SystemExit(1)


if __name__ == "__main__":
    main()
