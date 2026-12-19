# -*- coding: utf-8 -*-
"""fetch_arxiv.py — 按 arXiv_ids.csv 把 5,000 篇公开论文逐篇下回来。

arXiv_ids.csv 是项目实际用到的 5,000 篇论文的编号清单（10 个领域各 500 篇）。
本脚本只做一件事：读清单 → 到 arxiv.org 下 PDF，用来验证「论文语料 = arXiv 公开论文」。

用法（在仓库根目录）：
    python scripts\\fetch_arxiv.py --limit 20            # 先试 20 篇
    python scripts\\fetch_arxiv.py --out D:\\arxiv_pdf    # 全量，默认 ./arxiv_pdf
    python scripts\\fetch_arxiv.py --id 1012.5415v1     # 只下一指定的编号

注意：arXiv 是公共学术站点，脚本每篇之间默认停 3 秒（--sleep 可调）。
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_IDS = os.path.join(os.path.dirname(HERE), "arXiv_ids.csv")
UA = {"User-Agent": "ai-library-course-project/1.0 (dataset citation helper)"}


def read_ids(path):
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            aid = (r.get("arXiv编号") or "").strip()
            if aid:
                rows.append(aid)
    return rows


def fname(aid: str) -> str:
    return aid.replace("/", "_") + ".pdf"


def fetch_one(aid: str, out_dir: str, timeout: int = 60, retries: int = 3) -> bool:
    out = os.path.join(out_dir, fname(aid))
    if os.path.exists(out) and os.path.getsize(out) > 1024:
        return True
    url = f"https://arxiv.org/pdf/{aid}"
    for k in range(1, retries + 1):
        try:
            r = requests.get(url, headers=UA, timeout=timeout, stream=True)
            if r.status_code == 200 and r.headers.get("content-type", "").lower().startswith("application/pdf"):
                tmp = out + ".part"
                with open(tmp, "wb") as f:
                    for block in r.iter_content(1 << 16):
                        if block:
                            f.write(block)
                if os.path.getsize(tmp) > 1024:
                    os.replace(tmp, out)
                    return True
            print(f"  [fail {k}/{retries}] {aid} HTTP {r.status_code}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  [fail {k}/{retries}] {aid} {type(e).__name__}: {e}", flush=True)
        time.sleep(3 * k)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default=DEFAULT_IDS, help="arXiv_ids.csv 路径")
    ap.add_argument("--out", default="arxiv_pdf", help="PDF 输出目录")
    ap.add_argument("--limit", type=int, default=0, help="只下前 N 篇（0 = 全部）")
    ap.add_argument("--id", default="", help="只下这一个编号")
    ap.add_argument("--sleep", type=float, default=3.0, help="每篇间隔秒数")
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    ids = [a.id] if a.id else read_ids(a.ids)
    if a.limit:
        ids = ids[:a.limit]
    print(f"待下 {len(ids)} 篇 → {a.out}", flush=True)
    ok = skip = 0
    for i, aid in enumerate(ids, 1):
        existed = os.path.exists(os.path.join(a.out, fname(aid)))
        good = fetch_one(aid, a.out)
        ok += bool(good)
        skip += bool(good and existed)
        if not good:
            print(f"  [miss] {aid}", flush=True)
        if i % 50 == 0:
            print(f"  {i}/{len(ids)}  ok={ok}", flush=True)
        if a.sleep and i < len(ids):
            time.sleep(a.sleep)
    print(f"完成：成功 {ok}（其中已存在跳过 {skip}），失败 {len(ids) - ok}")
    return 0 if ok == len(ids) else 1


if __name__ == "__main__":
    sys.exit(main())