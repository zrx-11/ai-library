# -*- coding: utf-8 -*-
"""download_ocr_model.py — 拉 OCR 权重，支持 GLM-OCR / Xiaomi-OCR-0

为什么不用 huggingface_hub：
国内直连 huggingface.co 拉大文件实测 0.01 MB/s（8 秒读超时），hf-mirror 也会
302 到 cas-bridge.xethub.hf.co，同样拉不动。ModelScope 上是同源镜像
（GLM-OCR 是 ZhipuAI/GLM-OCR，小米是 xiaomi-research/Xiaomi-OCR-0），
实测 32 MB/s。

用法：
    venv\\Scripts\\python.exe scripts\\download_ocr_model.py --model all
    venv\\Scripts\\python.exe scripts\\download_ocr_model.py --model xiaomi
    venv\\Scripts\\python.exe scripts\\download_ocr_model.py --model glm --dest D:\\models\\GLM-OCR

断点续传：已完整的文件跳过，下到一半的从 .part 接着下。
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import requests

MODELS = {
    "glm": {
        "repo": "ZhipuAI/GLM-OCR",
        "dir": "GLM-OCR",
        "note": "智谱 GLM-OCR 0.9B，MIT，bf16 约 2.5 GB",
    },
    "xiaomi": {
        "repo": "xiaomi-research/Xiaomi-OCR-0",
        "dir": "Xiaomi-OCR-0",
        "note": "小米 Xiaomi-OCR-0 0.8B，Apache-2.0，bf16 约 1.7 GB",
    },
}

API = "https://www.modelscope.cn/api/v1/models/{}/repo/files?Revision=master&Root="
RAW = "https://www.modelscope.cn/api/v1/models/{}/repo?Revision=master&FilePath={}"

# 文档、示例图、评测产物对推理没用，跳过
SKIP_EXT = (".md", ".jpg", ".jpeg", ".png", ".gif", ".pdf", ".txt")
SKIP_NAME = {"README.md", "README_zh.md", ".gitattributes", "assets", "example_pics", ".eval_results"}


def list_files(repo: str) -> list[tuple[str, int]]:
    r = requests.get(API.format(repo), timeout=30)
    r.raise_for_status()
    out = []
    for f in r.json()["Data"]["Files"]:
        if f.get("Type") != "blob":
            continue
        p = f["Path"]
        if p in SKIP_NAME or p.lower().endswith(SKIP_EXT):
            continue
        out.append((p, int(f.get("Size") or 0)))
    return out


def download(repo: str, path: str, size: int, dest: str) -> None:
    url = RAW.format(repo, requests.utils.quote(path))
    dst = os.path.join(dest, path.replace("/", os.sep))
    os.makedirs(os.path.dirname(dst), exist_ok=True)

    if os.path.exists(dst) and size and os.path.getsize(dst) == size:
        print(f"  跳过 {path}（已完整 {size / 1048576:.1f} MB）")
        return

    part = dst + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    t0 = time.time()

    with requests.get(url, stream=True, timeout=(10, 60), headers=headers) as r:
        r.raise_for_status()
        mode = "ab" if have and r.status_code == 206 else "wb"
        if mode == "wb":
            have = 0
        with open(part, mode) as fh:
            done = have
            last = 0.0
            for chunk in r.iter_content(1024 * 512):
                if not chunk:
                    continue
                fh.write(chunk)
                done += len(chunk)
                if time.time() - last > 2:
                    last = time.time()
                    sp = done / 1048576 / max(time.time() - t0, 0.1)
                    print(f"    {path}: {done / 1048576:.1f}/{size / 1048576:.1f} MB  "
                          f"{sp:.1f} MB/s", flush=True)

    if os.path.exists(dst):
        os.remove(dst)
    os.replace(part, dst)
    print(f"  完成 {path}  {os.path.getsize(dst) / 1048576:.1f} MB  "
          f"{time.time() - t0:.0f}s", flush=True)


def fetch(key: str, dest_root: str) -> int:
    meta = MODELS[key]
    dest = os.path.join(dest_root, meta["dir"])
    os.makedirs(dest, exist_ok=True)
    print(f"\n[{key}] {meta['note']}")
    print(f"  目标目录：{dest}")

    files = list_files(meta["repo"])
    total = sum(s for _, s in files) / 1048576
    print(f"  待下载 {len(files)} 个文件，共 {total:.0f} MB")

    for p, s in files:
        try:
            download(meta["repo"], p, s, dest)
        except Exception as e:
            print(f"  失败 {p}: {type(e).__name__}: {e}")
            return 1
    return 0


def main() -> int:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="all", choices=["all", "glm", "xiaomi"])
    ap.add_argument("--dest", default=os.path.join(root, "models"), help="模型根目录，默认 models/")
    args = ap.parse_args()

    keys = list(MODELS) if args.model == "all" else [args.model]
    rc = 0
    for k in keys:
        rc |= fetch(k, args.dest)
    print("\n全部完成。" if rc == 0 else "\n有文件没下完，重跑会断点续传。")
    return rc


if __name__ == "__main__":
    sys.exit(main())
