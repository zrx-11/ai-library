r"""agent_dt.py — DeepTutor 桥接：书库后端 → deeptutor CLI
用法：dt_run(capability, message, timeout, extra) -> {"ok": bool, "text": str}
说明：DeepTutor 内置在项目根目录 `<项目根>\\DeepTutor`（venv .venv-dt），与 ai-library 同级。
      --format json 输出为 NDJSON 事件流，最终回答在 metadata.call_role=="finish" 的块中。
      已核实（deeptutor_cli/common.py stream_turn_as_json）：每行一个 json.dumps 事件。
"""
import subprocess
import json
import os

# DeepTutor 内置在项目根目录：<项目根>\DeepTutor（与 ai-library 同级）。
# 可用环境变量覆盖：AILIB_DT_HOME / DEEPTUTOR_ROOT（目录）、
# AILIB_DT_PYTHON / DEEPTUTOR_PYTHON（解释器）、AILIB_DT_EXE（旧入口）。
_HERE = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_DT_HOME = os.path.join(os.path.dirname(_HERE), "DeepTutor")
DT_HOME = os.environ.get("AILIB_DT_HOME") or os.environ.get("DEEPTUTOR_ROOT") or _DEFAULT_DT_HOME


def default_dt_python(dt_home: str) -> str:
    """未显式指定解释器时，兼容 Windows Scripts/python.exe 与 Linux bin/python。"""
    win = os.path.join(dt_home, ".venv-dt", "Scripts", "python.exe")
    nix = os.path.join(dt_home, ".venv-dt", "bin", "python")
    if os.name == "nt":
        return win if os.path.exists(win) or not os.path.exists(nix) else nix
    return nix if os.path.exists(nix) or not os.path.exists(win) else win


DT_PY = os.environ.get("AILIB_DT_PYTHON") or os.environ.get("DEEPTUTOR_PYTHON") or default_dt_python(DT_HOME)
DT_EXE = os.environ.get("AILIB_DT_EXE") or DT_PY


def _parse_ndjson(out: str) -> str:
    """解析 NDJSON 事件流。
    结构（已实测）：最终完整答案在 type=result 的 metadata.response；
    流式分片在 type=content 的 content 字段（call_role=finish）。
    """
    # 1) 优先：type=result → metadata.response（最终完整答案）
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except Exception:
            continue
        if isinstance(item, dict) and item.get("type") == "result":
            meta = item.get("metadata") or {}
            resp = meta.get("response")
            if isinstance(resp, str) and resp.strip():
                return resp.strip()
    # 2) 分片可能刚好切在 **、公式或换行之间，按原样拼接，优先使用最终答复。
    texts, final = [], []
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except Exception:
            continue
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        role = str(meta.get("call_role") or "")
        content = str(item.get("content") or "")
        if item.get("type") == "content" and content and role != "narration":
            texts.append(content)
            if role == "finish":
                final.append(content)
    return "".join(final).strip() or "".join(texts).strip()


def _parse_session(out: str) -> str:
    """从 NDJSON 事件中取出 session id（用于把本次问答同步到书架笔记）。"""
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except Exception:
            continue
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        sid = meta.get("session_id") or item.get("session_id") or ""
        if item.get("type") == "session" and sid:
            return str(sid)
        if item.get("type") == "result" and sid:
            return str(sid)
    return ""


def dt_run(capability: str, message: str, timeout: int = 300, extra=None):
    """调用 DeepTutor 能力。capability: chat / deep_solve / ask_questions / mastery_path 等。"""
    try:
        env = dict(os.environ)
        env["DEEPTUTOR_HOME"] = DT_HOME
        if os.environ.get("AILIB_DT_EXE"):
            cmd = [DT_EXE, "run", capability, message, "-l", "zh", "--format", "json"]
        else:
            cmd = [DT_PY, "-m", "deeptutor_cli", "run", capability, message, "-l", "zh", "--format", "json"]
        for k, v in (extra or {}).items():
            cmd += [f"--{k}", str(v)]
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            cwd=DT_HOME, env=env, encoding="utf-8", errors="replace",
        )
        out = (p.stdout or "") + (p.stderr or "")
        # CLI 在模型 401/限流等失败时仍可能返回退出码 0，但会输出 type=error 事件；
        # 优先把它报告为失败，避免把错误文本当成正常回答。
        for line in out.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if isinstance(ev, dict) and ev.get("type") == "error":
                msg = str(ev.get("content") or ev.get("text") or "").strip()
                if msg:
                    return {"ok": False, "text": msg}
        sid = _parse_session(out)
        text = _parse_ndjson(out)
        if not text:
            for line in reversed(out.splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    try:
                        d = json.loads(line)
                        t = d.get("content") or d.get("text") or ""
                        if str(t).strip():
                            text = str(t).strip()
                            break
                    except Exception:
                        pass
        if not text:
            return {"ok": False, "text": "无回答输出。CLI 末尾：\n" + out[-800:], "session": sid}
        return {"ok": True, "text": text, "session": sid, "raw": out[-300:]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": f"DeepTutor 调用超时（>{timeout}s）。模型未配置或服务未启动？"}
    except FileNotFoundError:
        return {"ok": False, "text": f"未找到 DeepTutor 解释器：{DT_PY}（应位于 DeepTutor/.venv-dt 下，可用 DEEPTUTOR_PYTHON 覆盖）"}
    except Exception as e:
        return {"ok": False, "text": f"桥接失败：{type(e).__name__}: {e}"}


if __name__ == "__main__":
    # 自测：python agent_dt.py [capability] "问题"
    import sys
    cap = "chat"
    if len(sys.argv) >= 3:
        cap = sys.argv[1]
        msg = sys.argv[2]
    else:
        msg = sys.argv[1] if len(sys.argv) > 1 else "用一句话介绍你自己"
    r = dt_run(cap, msg, timeout=240)
    print("ok:", r["ok"])
    print(r["text"][:2000])
