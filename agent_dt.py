"""agent_dt.py — DeepTutor 桥接：书库后端 → deeptutor CLI
用法：dt_run(capability, message, timeout, extra) -> {"ok": bool, "text": str}
说明：DeepTutor 独立安装于 C:\\Users\\asus\\Desktop\\DeepTutor（venv .venv-dt）。
      --format json 输出为 NDJSON 事件流，最终回答在 metadata.call_role=="finish" 的块中。
      已核实（deeptutor_cli/common.py stream_turn_as_json）：每行一个 json.dumps 事件。
"""
import subprocess
import json
import os

# DeepTutor 安装位置：默认本机路径；可通过环境变量覆盖（clone 到别的机器时用）
#   set AILIB_DT_HOME=D:\deeptutor
#   set AILIB_DT_EXE=D:\deeptutor\.venv-dt\Scripts\deeptutor.exe
DT_HOME = os.environ.get("AILIB_DT_HOME", r"C:\Users\asus\Desktop\DeepTutor")
DT_EXE = os.environ.get("AILIB_DT_EXE", os.path.join(DT_HOME, ".venv-dt", "Scripts", "deeptutor.exe"))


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
    # 2) 回退：拼接 content 流式分片
    texts = []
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
        if item.get("type") == "content" and content.strip() and role != "narration":
            texts.append(content.strip())
    return "\n".join(texts).strip()


def dt_run(capability: str, message: str, timeout: int = 300, extra=None):
    """调用 DeepTutor 能力。capability: chat / deep_solve / ask_questions / mastery_path 等。"""
    try:
        env = dict(os.environ)
        env["DEEPTUTOR_HOME"] = DT_HOME
        cmd = [DT_EXE, "run", capability, message, "-l", "zh", "--format", "json"]
        for k, v in (extra or {}).items():
            cmd += [f"--{k}", str(v)]
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            cwd=DT_HOME, env=env, encoding="utf-8", errors="replace",
        )
        out = (p.stdout or "") + (p.stderr or "")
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
            return {"ok": False, "text": "无回答输出。CLI 末尾：\n" + out[-800:]}
        return {"ok": True, "text": text, "raw": out[-300:]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": f"DeepTutor 调用超时（>{timeout}s）。模型未配置或服务未启动？"}
    except FileNotFoundError:
        return {"ok": False, "text": "未找到 deeptutor.exe，请先完成 DeepTutor 安装。"}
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
