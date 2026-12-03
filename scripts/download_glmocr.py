# -*- coding: utf-8 -*-
"""download_glmocr.py — 拉 GLM-OCR 0.9B 权重到 models/GLM-OCR

为什么不用 huggingface_hub：
国内直连 huggingface.co 拉大文件实测 0.01 MB/s（8 秒读超时），hf-mirror 也会
302 到 cas-bridge.xethub.hf.co，同样拉不动。ModelScope 上的 ZhipuAI/GLM-OCR
是同源镜像（同样 MIT），实测 32 MB/s。

用法：
    venv\\Scripts\\python.exe scripts\\download_glmocr.py
    venv\\Scripts\\python.exe scripts\\download_glmocr.py --dest D:\\models\\GLM-OCR

断点续传：已经在的文件跳过，下到一半的从 .part 接着下。
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import requests

OWNER_REPO = "ZhipuAI/GLM-OCR"
API = "https://www.modelscope.cn/api/v1/models/{}/repo/files?Revision=master&Root="
RAW = "https://www.modelscope.cn/api/v1/models/{}/repo?Revision=master&FilePath={}"

# 文档、示例图对推理没用，跳过
SKIP_EXT = (".md", ".jpg", ".jpeg", ".png", ".gif", ".pdf", ".txt")


def default_dest() -> str:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "models", "GLM-OCR")


def list_files() -> list[tuple[str, int]]:
    r = requests.get(API.format(OWNER_REPO), timeout=30)
    r.raise_for_status()
    data = r.json()["Data"]["Files"]
    out = []
    for f in data:
        if f.get("Type") != "blob":
            continue
        p = f["Path"]
        if p.lower().endswith(SKIP_EXT):
            continue
        out.append((p, int(f.get("Size") or 0)))
    return out


def download(path: str, size: int, dest: str) -> None:
    url = RAW.format(OWNER_REPO, requests.utils.quote(path))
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=default_dest(), help="权重目录，默认 models/GLM-OCR")
    args = ap.parse_args()
    os.makedirs(args.dest, exist_ok=True)

    files = list_files()
    total = sum(s for _, s in files) / 1048576
    print(f"目标目录：{args.dest}")
    print(f"待下载 {len(files)} 个文件，共 {total:.0f} MB")

    for p, s in files:
        try:
            download(p, s, args.dest)
        except Exception as e:
            print(f"失败 {p}: {type(e).__name__}: {e}")
            return 1

    print("全部完成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
