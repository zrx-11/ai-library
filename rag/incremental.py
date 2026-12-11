"""增量入库：往已建好的 v2 索引追加新书，不重编码已有的 33.7 万块。

背景：全量建索引要重新编码 337,322 块并重建 BM25，加一本书等于重跑一遍。
这里把「新增」拆成五处追加：dense.npy、dense.faiss、lexical.pkl、
meta.jsonl / chunk_texts.pkl、bm25_post.pkl（含 bm25_tokens.pkl）。
每处都先写 .tmp 再 os.replace，中途失败可用 `rollback` 退回上一版。

用法：
    python -m rag.incremental status
    python -m rag.incremental add --text data/incoming/某某.txt --book "书名" --cat 小说
    python -m rag.incremental add --jsonl new_chunks.jsonl
    python -m rag.incremental rollback

注意：
- 文本按句号切块，目标 560 字、硬上限 620 字，与原索引的中位块长 543 对齐。
- 繁体书不做简繁转换，BM25 走 jieba 原字面，命中率会低；dense 仍可召回，
  这个差异在 docs/实验记录/13_增量入库.md 里单独记了一笔。
"""
import argparse
import gc
import json
import math
import os
import pickle
import re
import time
from array import array
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
IDX = DATA / "index_v2"
CORPUS = DATA / "corpus"

TARGET, HARD = 560, 620
HEAD_RE = re.compile(
    r"^\s*(第[一二三四五六七八九十百千零〇0-9]+[則则回章節节卷篇]|Chapter\s+\d+|卷[一二三四五六七八九十]+)")
SENT_END = "。！？；!?;"


# ---------------- 文本整理 ----------------

def split_flat(flat, target=TARGET, hard=HARD):
    """把一段连续正文切成 <=hard 的块，尽量在句末断开。"""
    out, i, n = [], 0, len(flat)
    while i < n:
        end = min(i + hard, n)
        if end < n:
            cut = -1
            for ch in SENT_END:
                cut = max(cut, flat.rfind(ch, i + target, end))
            if cut > i:
                end = cut + 1
        piece = flat[i:end].strip()
        if piece:
            out.append(piece)
        i = end
    return out


def text_to_rows(text, book, cat="", target=TARGET, hard=HARD):
    """按章节切分，再按句长打包；返回与 book_chunks_v2.jsonl 同构的行。"""
    rows, chapter, buf = [], "", []

    def flush():
        if not buf:
            return
        flat = "".join(buf).strip()
        buf.clear()
        for k, piece in enumerate(split_flat(flat, target, hard)):
            head = "[书] %s" % book
            if chapter:
                head += "\n[%s]" % chapter
            rows.append({
                "book": book, "chapter": chapter, "type": "book", "cat": cat,
                "page_start": 0, "page_end": 0,
                "text": head + "\n" + piece,
            })

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if HEAD_RE.match(line) and len(line) <= 40:
            flush()
            chapter = line
            continue
        buf.append(line)
    flush()
    return rows


def load_jsonl_rows(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


# ---------------- 五处追加 ----------------

def append_dense(dense_path, vecs, block=20000):
    src = np.load(dense_path, mmap_mode="r")
    n, dim = src.shape
    if vecs.shape[1] != dim:
        raise ValueError("维度不一致：索引 %d，新向量 %d" % (dim, vecs.shape[1]))
    tmp = dense_path.with_suffix(".npy.tmp")
    dst = np.lib.format.open_memmap(tmp, mode="w+", dtype=np.float32,
                                    shape=(n + len(vecs), dim))
    for i in range(0, n, block):
        end = min(i + block, n)
        dst[i:end] = src[i:end]
    dst[n:] = vecs.astype(np.float32)
    dst.flush()
    del dst, src
    gc.collect()
    os.replace(tmp, dense_path)
    return n


def append_faiss(faiss_path, vecs):
    import faiss
    index = faiss.read_index(str(faiss_path))
    n0 = index.ntotal
    index.add(np.ascontiguousarray(vecs, dtype=np.float32))
    tmp = faiss_path.with_suffix(".faiss.tmp")
    faiss.write_index(index, str(tmp))
    del index
    gc.collect()
    os.replace(tmp, faiss_path)
    return n0


def append_pickle_list(path, items):
    with open(path, "rb") as f:
        data = pickle.load(f)
    n0 = len(data)
    data.extend(items)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "wb") as f:
        pickle.dump(data, f, protocol=4)
    del data
    gc.collect()
    os.replace(tmp, path)
    return n0


def append_meta(meta_path, rows, start_id):
    with open(meta_path, "a", encoding="utf-8", newline="\n") as f:
        for k, r in enumerate(rows):
            f.write(json.dumps({
                "id": start_id + k, "type": r.get("type", "book"),
                "cat": r.get("cat", ""), "book": r.get("book") or r.get("title", ""),
                "title": r.get("title", ""), "year": r.get("year", ""),
                "chapter": r.get("chapter", ""),
                "page_start": r.get("page_start", 0), "page_end": r.get("page_end", 0),
                "chunk_type": r.get("chunk_type", ""),
            }, ensure_ascii=False) + "\n")


def bm25_add(cache_path, tokens_path, texts):
    """把新块并进 BM25：追加倒排、重算 avgdl 与全部词项 idf。"""
    from .bm25_index import tok_ids
    from . import bm25_index as bi

    with open(cache_path, "rb") as f:
        j = pickle.load(f)
    post, dl = j["post"], j["dl"]
    n0 = len(dl)
    toks = []
    for k, t in enumerate(texts):
        ids = tok_ids(t)
        toks.append(ids)
        did = n0 + k
        dl.append(len(ids))
        cnt = {}
        for x in ids:
            cnt[x] = cnt.get(x, 0) + 1
        for x, c in cnt.items():
            pl = post.get(x)
            if pl is None:
                pl = post[x] = [array("I"), array("H")]
            pl[0].append(did)
            pl[1].append(c if c < 65535 else 65535)
    n = len(dl)
    avgdl = sum(dl) / max(n, 1)
    idf = {t: math.log(1 + (n - len(p[0]) + 0.5) / (len(p[0]) + 0.5))
           for t, p in post.items()}
    j["idf"], j["avgdl"] = idf, avgdl
    tmp = cache_path.with_suffix(".pkl.tmp")
    with open(tmp, "wb") as f:
        pickle.dump(j, f, protocol=4)
    del post, dl, idf, j
    gc.collect()
    os.replace(tmp, cache_path)

    # 词表同步追加，保证将来全量重建 BM25 时 doc id 对得上
    with open(tokens_path, "rb") as f:
        docs = pickle.load(f)
    docs.extend(toks)
    tmp = tokens_path.with_suffix(".pkl.tmp")
    with open(tmp, "wb") as f:
        pickle.dump(docs, f, protocol=4)
    del docs
    gc.collect()
    os.replace(tmp, tokens_path)
    return n0, len(toks)


def apply_append(rows, vecs, lex, tokens, index_dir=IDX, corpus_dir=CORPUS,
                 meta_prefix="--text"):
    """把已经编码好的新块写进五处产物；返回各阶段耗时。"""
    meta_path = index_dir / "meta.jsonl"
    with open(meta_path, encoding="utf-8") as f:
        n = sum(1 for _ in f)
    if len(rows) != len(vecs) or len(rows) != len(lex):
        raise ValueError("行数/向量数/稀疏数不一致：%d/%d/%d"
                         % (len(rows), len(vecs), len(lex)))

    journal = index_dir / "incremental.journal"
    journal.write_text(json.dumps({
        "prev_n": n, "new_n": n + len(rows), "rows": len(rows),
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
    }, ensure_ascii=False), encoding="utf-8")

    t = {}
    t0 = time.time(); append_dense(index_dir / "dense.npy", vecs)
    t["dense"] = time.time() - t0
    t0 = time.time(); append_faiss(index_dir / "dense.faiss", vecs)
    t["faiss"] = time.time() - t0
    t0 = time.time(); append_pickle_list(index_dir / "lexical.pkl", lex)
    t["lexical"] = time.time() - t0
    t0 = time.time(); append_pickle_list(corpus_dir / "chunk_texts.pkl",
                                        [r["text"] for r in rows])
    t["texts"] = time.time() - t0
    t0 = time.time(); append_meta(meta_path, rows, n)
    t["meta"] = time.time() - t0
    t0 = time.time()
    bm25_add(index_dir / "bm25_post.pkl", corpus_dir / "bm25_tokens.pkl",
             [r["text"] for r in rows])
    t["bm25"] = time.time() - t0

    man = index_dir / "incremental_manifest.json"
    rec = json.loads(man.read_text(encoding="utf-8")) if man.exists() else {"batches": []}
    rec["batches"].append({
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "book": sorted({r.get("book", "") for r in rows})[:3],
        "chunks": len(rows), "prev_n": n, "new_n": n + len(rows),
        "source": meta_prefix, "seconds": round(sum(t.values()), 1),
    })
    man.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    journal.unlink(missing_ok=True)
    return t


# ---------------- 状态与回滚 ----------------

def read_status(index_dir=IDX, corpus_dir=CORPUS):
    import faiss
    st = {}
    with open(index_dir / "meta.jsonl", encoding="utf-8") as f:
        st["meta"] = sum(1 for _ in f)
    st["dense"] = int(np.load(index_dir / "dense.npy", mmap_mode="r").shape[0])
    st["faiss"] = int(faiss.read_index(str(index_dir / "dense.faiss")).ntotal)
    with open(index_dir / "lexical.pkl", "rb") as f:
        st["lexical"] = len(pickle.load(f))
    with open(corpus_dir / "chunk_texts.pkl", "rb") as f:
        st["texts"] = len(pickle.load(f))
    with open(index_dir / "bm25_post.pkl", "rb") as f:
        st["bm25"] = len(pickle.load(f)["dl"])
    st["consistent"] = len(set(st.values())) == 1
    st["journal"] = (index_dir / "incremental.journal").exists()
    man = index_dir / "incremental_manifest.json"
    st["batches"] = json.loads(man.read_text(encoding="utf-8"))["batches"] if man.exists() else []
    return st


def rollback(index_dir=IDX, corpus_dir=CORPUS):
    """退回最近一批增量：截断五处产物，重建 faiss。"""
    import faiss
    man = index_dir / "incremental_manifest.json"
    if not man.exists():
        raise SystemExit("没有增量记录，无需回滚")
    rec = json.loads(man.read_text(encoding="utf-8"))
    if not rec["batches"]:
        raise SystemExit("没有增量记录，无需回滚")
    last = rec["batches"][-1]
    keep, drop = last["prev_n"], last["new_n"]

    src = np.load(index_dir / "dense.npy", mmap_mode="r")
    dim = src.shape[1]
    tmp = index_dir / "dense.npy.tmp"
    dst = np.lib.format.open_memmap(tmp, mode="w+", dtype=np.float32, shape=(keep, dim))
    for i in range(0, keep, 20000):
        end = min(i + 20000, keep)
        dst[i:end] = src[i:end]
    dst.flush(); del dst, src; gc.collect()
    os.replace(tmp, index_dir / "dense.npy")

    dense = np.load(index_dir / "dense.npy", mmap_mode="r")
    index = faiss.IndexFlatIP(dim)
    index.add(np.ascontiguousarray(dense, dtype=np.float32))
    faiss.write_index(index, str(index_dir / "dense.faiss"))
    del index, dense; gc.collect()

    for p in (index_dir / "lexical.pkl", corpus_dir / "chunk_texts.pkl",
              corpus_dir / "bm25_tokens.pkl"):
        with open(p, "rb") as f:
            data = pickle.load(f)
        del data[keep:]
        tmp = p.with_suffix(p.suffix + ".tmp")
        with open(tmp, "wb") as f:
            pickle.dump(data, f, protocol=4)
        del data; gc.collect()
        os.replace(tmp, p)

    lines = (index_dir / "meta.jsonl").read_text(encoding="utf-8").splitlines()
    (index_dir / "meta.jsonl").write_text("\n".join(lines[:keep]) + "\n", encoding="utf-8")

    with open(index_dir / "bm25_post.pkl", "rb") as f:
        j = pickle.load(f)
    j["dl"] = j["dl"][:keep]
    post = {}
    for t, pl in j["post"].items():
        ids, tfs = pl
        keepidx = [k for k, d in enumerate(ids) if d < keep]
        if keepidx:
            post[t] = [array("I", [ids[k] for k in keepidx]),
                       array("H", [tfs[k] for k in keepidx])]
    j["post"] = post
    n = len(j["dl"])
    j["avgdl"] = sum(j["dl"]) / max(n, 1)
    j["idf"] = {t: math.log(1 + (n - len(p[0]) + 0.5) / (len(p[0]) + 0.5))
                for t, p in post.items()}
    with open(index_dir / "bm25_post.pkl", "wb") as f:
        pickle.dump(j, f, protocol=4)

    rec["batches"].pop()
    man.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    return keep


# ---------------- CLI ----------------

def add_book(text=None, jsonl=None, book="", cat="", index_dir=IDX, corpus_dir=CORPUS,
             device="cuda", dry_run=False, batch=24):
    t0 = time.time()
    if jsonl:
        rows = load_jsonl_rows(jsonl)
        if book:
            rows = [r for r in rows if (r.get("book") or r.get("title")) == book]
    else:
        text = Path(text).read_text(encoding="utf-8-sig")
        rows = text_to_rows(text, book, cat)
    if not rows:
        raise SystemExit("没有可入库的块")
    print("[inc] 新块 %d，平均 %d 字" % (len(rows), sum(len(r["text"]) for r in rows) // len(rows)),
          flush=True)
    if dry_run:
        return rows, None

    from .embedder import BGE
    emb = BGE(device=device)
    vecs, lex = [], []
    t1 = time.time()
    for i in range(0, len(rows), batch):
        d, l = emb.encode([r["text"] for r in rows[i:i + batch]], batch_size=batch)
        vecs.append(d); lex.extend(l)
        print("  %d/%d %.1fs" % (min(i + batch, len(rows)), len(rows), time.time() - t1),
              flush=True)
    vecs = np.concatenate(vecs, axis=0).astype(np.float32)
    enc_s = time.time() - t1

    t = apply_append(rows, vecs, lex, None, index_dir=index_dir, corpus_dir=corpus_dir)
    print("[inc] 编码 %d 块 %.1fs = %.2f 块/秒" % (len(rows), enc_s, len(rows) / max(enc_s, 1e-6)),
          flush=True)
    print("[inc] 追加耗时 " + "，".join("%s %.1fs" % (k, v) for k, v in t.items()),
          flush=True)
    print("[inc] 总耗时 %.1fs" % (time.time() - t0), flush=True)
    return rows, t


def main(argv=None):
    ap = argparse.ArgumentParser(description="v2 索引增量入库")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("status", help="核对五处产物条数")
    s.add_argument("--index", default=str(IDX))
    s.add_argument("--corpus", default=str(CORPUS))

    a = sub.add_parser("add", help="追加新书")
    g = a.add_mutually_exclusive_group(required=True)
    g.add_argument("--text", help="纯文本文件（UTF-8）")
    g.add_argument("--jsonl", help="已分块的 jsonl，字段同 book_chunks_v2.jsonl")
    a.add_argument("--book", default="", help="书名；--jsonl 时可只取该书")
    a.add_argument("--cat", default="", help="分类")
    a.add_argument("--device", default="cuda")
    a.add_argument("--dry-run", action="store_true", help="只分块，不写索引")
    a.add_argument("--index", default=str(IDX))
    a.add_argument("--corpus", default=str(CORPUS))

    r = sub.add_parser("rollback", help="退回最近一批增量")
    r.add_argument("--index", default=str(IDX))
    r.add_argument("--corpus", default=str(CORPUS))

    args = ap.parse_args(argv)
    if args.cmd == "status":
        st = read_status(Path(args.index), Path(args.corpus))
        for k in ("meta", "dense", "faiss", "lexical", "texts", "bm25"):
            print("%-8s %d" % (k, st[k]))
        print("一致" if st["consistent"] else "不一致（有产物没写完）")
        print("未完成日志：%s" % ("有" if st["journal"] else "无"))
        for b in st["batches"][-5:]:
            print("  %s %s %d 块 %.1fs" % (b["time"], "/".join(b["book"]), b["chunks"], b["seconds"]))
        return 0
    if args.cmd == "add":
        add_book(text=args.text, jsonl=args.jsonl, book=args.book, cat=args.cat,
                 index_dir=Path(args.index), corpus_dir=Path(args.corpus),
                 device=args.device, dry_run=args.dry_run)
        return 0
    if args.cmd == "rollback":
        keep = rollback(Path(args.index), Path(args.corpus))
        print("[inc] 已退回 %d 块" % keep)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
