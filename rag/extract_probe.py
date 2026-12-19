"""批量抽取抽样：拿真实语料里的 PDF，量一遍页数、字数、块数与耗时。

用法：
    python -m rag.extract_probe --limit 12 --out data/incoming/extract_sample.json

它只调 `rag.extract.to_text` 与 `rag.incremental.text_to_rows`，不建索引、不载模型。
目录里有扫描件时，`to_text` 会抛“需要先 OCR”，脚本把它记成 error，不中断。
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from pathlib import Path

from .config import LIBRARY
from .extract import to_text
from .incremental import text_to_rows


def load_catalog(path):
    table = {}
    p = Path(path)
    if not p.exists():
        return table
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("path"):
                table[row["path"]] = row
    return table


def pick_pdfs(src, limit, seed):
    files = sorted(Path(src).rglob("*.pdf"))
    if len(files) <= limit:
        return files
    return random.Random(seed).sample(files, limit)


def one(path, catalog):
    t0 = time.time()
    item = {"path": str(path), "cat": path.parent.name, "status": "ok"}
    try:
        txt, info = to_text(path)
        text = Path(txt).read_text(encoding="utf-8")
        rows = text_to_rows(text, path.stem, path.parent.name)
        item.update({
            "pages": info.get("pages", 0),
            "chars": info.get("chars", 0),
            "kind": info.get("kind", ""),
            "extract_seconds": info.get("seconds", 0.0),
            "chunks": len(rows),
            "avg_chunk": round(sum(len(r["text"]) for r in rows) / max(len(rows), 1), 1),
            "paged_rows": sum(1 for r in rows if r.get("page_start")),
            "first_page": rows[0].get("page_start", 0) if rows else 0,
            "last_page": rows[-1].get("page_end", 0) if rows else 0,
        })
        base = catalog.get(str(path))
        if base:
            item["catalog_pages"] = base.get("pages", 0)
            item["catalog_chars"] = base.get("chars", 0)
    except Exception as exc:  # 扫描件、坏文件都记下来，继续下一本
        item.update({"status": "error", "error": "%s: %s" % (type(exc).__name__, exc)})
    item["seconds"] = round(time.time() - t0, 2)
    return item


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(LIBRARY))
    ap.add_argument("--catalog", default="data/corpus/catalog_v2.jsonl")
    ap.add_argument("--limit", type=int, default=12)
    ap.add_argument("--seed", type=int, default=20261211)
    ap.add_argument("--out", default="data/incoming/extract_sample.json")
    args = ap.parse_args(argv)

    catalog = load_catalog(args.catalog)
    files = pick_pdfs(args.src, args.limit, args.seed)
    items = [one(p, catalog) for p in files]
    ok = [x for x in items if x["status"] == "ok"]
    times = [x["extract_seconds"] for x in ok]
    summary = {
        "n": len(items),
        "ok": len(ok),
        "error": len(items) - len(ok),
        "pages": sum(x["pages"] for x in ok),
        "chars": sum(x["chars"] for x in ok),
        "chunks": sum(x["chunks"] for x in ok),
        "total_seconds": round(sum(x["extract_seconds"] for x in ok), 1),
        "median_seconds": round(statistics.median(times), 2) if times else 0,
        "p90_seconds": round(sorted(times)[int(len(times) * 0.9) - 1], 2) if times else 0,
        "chars_per_page": round(sum(x["chars"] for x in ok) / max(sum(x["pages"] for x in ok), 1), 1),
        "paged_rows": sum(x["paged_rows"] for x in ok),
        "rows": sum(x["chunks"] for x in ok),
    }
    summary["paged_ratio"] = round(summary["paged_rows"] / max(summary["rows"], 1), 3)
    out = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "src": args.src,
           "seed": args.seed, "summary": summary, "items": items}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    for x in items:
        if x["status"] == "ok":
            print("[ok] %5.1fs %3d页 %6d字 %3d块 p%d-%d %s" % (
                x["extract_seconds"], x["pages"], x["chars"], x["chunks"],
                x["first_page"], x["last_page"], Path(x["path"]).name[:40]))
        else:
            print("[err] %s %s" % (Path(x["path"]).name[:40], x["error"][:90]))
    print("写入 " + args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
