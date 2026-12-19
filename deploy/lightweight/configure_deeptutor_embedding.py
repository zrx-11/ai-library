#!/usr/bin/env python3
"""把 DeepTutor 的 embedding 配置从本地 Ollama/bge-m3 切到远程 API（轻量版）。

用法（在 ai-library 仓库根目录）：
  export AILIB_EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1/embeddings
  export AILIB_EMBEDDING_API_KEY=sk-xxx
  export AILIB_EMBEDDING_MODEL=BAAI/bge-m3
  export AILIB_EMBEDDING_DIM=1024
  python deploy/lightweight/configure_deeptutor_embedding.py --deeptutor-home /opt/DeepTutor

也支持直接传参数：
  python deploy/lightweight/configure_deeptutor_embedding.py \
    --settings /opt/DeepTutor/data/user/settings/model_catalog.json \
    --base-url https://api.siliconflow.cn/v1 --api-key sk-xxx \
    --model BAAI/bge-m3 --dimension 1024 --binding openai

只改 services.embedding 的激活 profile，不碰 LLM 配置；写之前自动备份。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

DEFAULT_BINDING = "openai"


def normalize_endpoint(base: str) -> str:
    url = (base or "").strip().rstrip("/")
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        raise ValueError("base-url 必须以 http:// 或 https:// 开头")
    if url.endswith("/embeddings"):
        return url
    if url.endswith("/v1"):
        return url + "/embeddings"
    return url + "/v1/embeddings"


def default_settings() -> Path:
    home = (os.environ.get("DEEPTUTOR_HOME") or os.environ.get("DEEPTUTOR_ROOT")
            or os.environ.get("AILIB_DT_HOME"))
    if home:
        return Path(home).expanduser() / "data" / "user" / "settings" / "model_catalog.json"
    here = Path(__file__).resolve().parents[2]
    return here.parent / "DeepTutor" / "data" / "user" / "settings" / "model_catalog.json"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="配置 DeepTutor 使用远程 OpenAI 兼容 embedding API")
    ap.add_argument("--settings", help="model_catalog.json 路径")
    ap.add_argument("--deeptutor-home", help="DeepTutor 根目录（其下 data/user/settings/model_catalog.json）")
    ap.add_argument("--base-url", default=os.environ.get("AILIB_EMBEDDING_BASE_URL", ""))
    ap.add_argument("--api-key", default=os.environ.get("AILIB_EMBEDDING_API_KEY", ""))
    ap.add_argument("--model", default=os.environ.get("AILIB_EMBEDDING_MODEL", "BAAI/bge-m3"))
    ap.add_argument("--dimension", type=int,
                    default=int(os.environ.get("AILIB_EMBEDDING_DIM", "1024") or 1024))
    ap.add_argument("--binding", default=os.environ.get("AILIB_EMBEDDING_BINDING", DEFAULT_BINDING))
    ap.add_argument("--dry-run", action="store_true", help="只打印将写入的配置，不落盘")
    args = ap.parse_args(argv)

    settings = Path(args.settings) if args.settings else (
        Path(args.deeptutor_home).expanduser() / "data" / "user" / "settings" / "model_catalog.json"
        if args.deeptutor_home else default_settings())
    if not settings.is_file():
        print(f"找不到 DeepTutor 配置文件：{settings}", file=sys.stderr)
        print("请确认 DeepTutor 已初始化（deeptutor init --non-interactive），或用 --settings 指定路径。",
              file=sys.stderr)
        return 2

    endpoint = normalize_endpoint(args.base_url)
    if not endpoint:
        print("缺少 --base-url 或 AILIB_EMBEDDING_BASE_URL", file=sys.stderr)
        return 2
    model = (args.model or "").strip()
    if not model:
        print("embedding 模型名不能为空", file=sys.stderr)
        return 2
    if args.dimension <= 0:
        print("embedding 维度必须大于 0", file=sys.stderr)
        return 2
    binding = (args.binding or DEFAULT_BINDING).strip() or DEFAULT_BINDING

    data = json.loads(settings.read_text(encoding="utf-8"))
    services = data.setdefault("services", {})
    emb = services.setdefault("embedding", {})
    profiles = emb.setdefault("profiles", [])
    active_id = emb.get("active_profile_id")
    profile = next((p for p in profiles if isinstance(p, dict) and p.get("id") == active_id), None)
    if profile is None:
        if profiles and isinstance(profiles[0], dict):
            profile = profiles[0]
        else:
            profile = {"id": "embedding-profile-agent-setup", "name": "Agent Setup"}
            profiles.append(profile)
            emb["active_profile_id"] = profile["id"]
    if not profile.get("id"):
        profile["id"] = emb.get("active_profile_id") or "embedding-profile-agent-setup"
        emb["active_profile_id"] = profile["id"]
    models = profile.setdefault("models", [])
    if not models or not isinstance(models[0], dict):
        models.insert(0, {"id": "embedding-model-agent-setup"})
    model_entry = models[0]
    if emb.get("active_model_id") and any(m.get("id") == emb["active_model_id"] for m in models if isinstance(m, dict)):
        model_entry = next(m for m in models if isinstance(m, dict) and m.get("id") == emb["active_model_id"])
    model_entry["model"] = model
    model_entry["dimension"] = args.dimension
    if not model_entry.get("id"):
        model_entry["id"] = "embedding-model-agent-setup"
    if not model_entry.get("name") or model_entry.get("name") == "bge-m3":
        model_entry["name"] = model
    emb["active_model_id"] = model_entry["id"]

    profile["binding"] = binding
    profile["base_url"] = endpoint
    profile["api_key"] = args.api_key or ""
    profile.setdefault("api_version", "")
    profile.setdefault("extra_headers", {})
    profile.setdefault("name", "Agent Setup")

    summary = {
        "settings": str(settings),
        "profile_id": profile.get("id"),
        "binding": binding,
        "base_url": endpoint,
        "model": model,
        "dimension": args.dimension,
        "api_key_set": bool(args.api_key),
    }
    if args.dry_run:
        print(json.dumps({"dry_run": True, **summary}, ensure_ascii=False, indent=2))
        return 0

    backup = settings.with_name(settings.name + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(settings, backup)
    tmp = settings.with_name(settings.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, settings)
    print(json.dumps({"ok": True, "backup": str(backup), **summary}, ensure_ascii=False, indent=2))
    print("注意：切换 embedding 后，旧 KB 向量索引可能需要重建；建议先备份 data/ 目录。", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())