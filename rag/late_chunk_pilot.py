"""阶段 B（缩小版）：9 本 gold 书的 Late Chunking 重编码与书内检索对照。

只重编码评测集覆盖的 9 本书，用现有 27 条 query 做书内 dense 检索，
同口径对比三个版本：
    base  —— 原索引向量（无上下文，CLS pooling）
    mean  —— Late Chunking，块区间 mean pooling
    cls   —— Late Chunking，块区间首 token（与原索引同 pooling 位置）

用法：
    python -m rag.late_chunk_pilot 20 10
"""

import ast
import io
import json
import math
import pickle
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from transformers import AutoTokenizer, AutoModel

DATA = Path(__file__).resolve().parent.parent / "data"
IDX = DATA / "index_v2"
QFILE = DATA / "corpus" / "eval_queries_v3.jsonl"
MODEL = Path(__file__).resolve().parent.parent / "models" / "bge-m3"
OUT = DATA / ("lc_bookeval_w%s_s%s.json" % (sys.argv[1] if len(sys.argv) > 1 else 20,
                                           sys.argv[2] if len(sys.argv) > 2 else 10))


def dcg(rels, k):
    return sum((2 ** r - 1) / math.log2(i + 2) for i, r in enumerate(rels[:k]))


def score_one(q, ranking, meta, k=10):
    gold = set(q["gold_chunks"])
    rel = [1 if d in gold else 0 for d in ranking[:k]]
    recall = len([r for r in rel if r]) / max(1, min(len(gold), k))
    mrr = 0.0
    for i, r in enumerate(rel):
        if r:
            mrr = 1.0 / (i + 1)
            break
    idcg = dcg(sorted(rel, reverse=True), k)
    return recall, mrr, (dcg(rel, k) / idcg if idcg else 0.0)


def main():
    win = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    stride = int(sys.argv[2]) if len(sys.argv) > 2 else 10
    t0 = time.time()

    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    queries = [json.loads(l) for l in io.open(QFILE, encoding="utf-8")]

    by_book = defaultdict(list)
    for m in meta:
        if m["type"] == "book":
            by_book[m["book"]].append(m["id"])
    for b in by_book:
        by_book[b].sort()

    gold_books = sorted({g for q in queries
                         for g in (ast.literal_eval(q["gold_books"])
                                   if isinstance(q["gold_books"], str) else q["gold_books"])})
    total = sum(len(by_book[b]) for b in gold_books if b in by_book)
    print("[books] %d 本 / %d 块" % (len(gold_books), total), flush=True)

    tok = AutoTokenizer.from_pretrained(str(MODEL))
    model = AutoModel.from_pretrained(str(MODEL), torch_dtype=torch.float16).cuda().eval()

    def pool_mean(h, am, s, e):
        seg = h[s:e]
        m = am[s:e].unsqueeze(-1).float()
        return F.normalize((seg * m).sum(0) / m.sum().clamp(min=1e-6), dim=-1)

    def pool_cls(h, s):
        return F.normalize(h[s], dim=-1)

    def encode_book(ids):
        acc_m, acc_c, cnt = {}, {}, {}
        n = len(ids)
        for s in range(0, n, stride):
            e = min(n, s + win)
            blocks = [texts[i] for i in ids[s:e]]
            sep = "\n"
            starts, pos = [], 0
            for b in blocks:
                starts.append(pos)
                pos += len(b) + len(sep)
            text = sep.join(blocks)
            enc = tok(text, return_tensors="pt", truncation=True, max_length=8192,
                      return_offsets_mapping=True)
            offs = enc["offset_mapping"][0].tolist()
            am = enc["attention_mask"].cuda()[0]
            with torch.no_grad():
                out = model(input_ids=enc["input_ids"].cuda(),
                            attention_mask=enc["attention_mask"].cuda())
            h = out.last_hidden_state[0]
            for j, b in enumerate(blocks):
                cs, ce = starts[j], starts[j] + len(b)
                tks = te = None
                for k, (a, bb) in enumerate(offs):
                    if bb > cs and a < ce:
                        if tks is None:
                            tks = k
                        te = k + 1
                if tks is None or te <= tks:
                    continue
                vm = pool_mean(h, am, tks, te)
                vc = pool_cls(h, tks)
                cid = ids[s + j]
                if cid in acc_m:
                    acc_m[cid] += vm
                    acc_c[cid] += vc
                    cnt[cid] += 1
                else:
                    acc_m[cid] = vm.clone()
                    acc_c[cid] = vc.clone()
                    cnt[cid] = 1
            if e >= n:
                break
        return ({c: F.normalize(v / cnt[c], dim=-1).cpu().numpy() for c, v in acc_m.items()},
                {c: F.normalize(v / cnt[c], dim=-1).cpu().numpy() for c, v in acc_c.items()})

    base_dense = np.load(IDX / "dense.npy", mmap_mode="r")

    # query 编码（一次，全部 90 条）
    qvecs = {}
    for qi, q in enumerate(queries):
        enc = tok(q["q"], return_tensors="pt", truncation=True, max_length=256)
        with torch.no_grad():
            o = model(input_ids=enc["input_ids"].cuda(),
                      attention_mask=enc["attention_mask"].cuda())
        qvecs[qi] = F.normalize(o.last_hidden_state[0][0], dim=-1).cpu().numpy().astype(np.float32)
    print("[query] %d 条 %.0fs" % (len(queries), time.time() - t0), flush=True)

    out = {"win": win, "stride": stride, "books": {}, "detail": []}

    for book in gold_books:
        if book not in by_book:
            continue
        ids = by_book[book]
        qis = [i for i, q in enumerate(queries)
               if book in (ast.literal_eval(q["gold_books"]) if isinstance(q["gold_books"], str)
                           else q["gold_books"])]
        if not qis:
            continue
        print("[book] %-32s %5d 块, %d 条 query ..." % (book[:32], len(ids), len(qis), ), end="", flush=True)
        tb = time.time()
        lm, lc = encode_book(ids)

        Mb = np.asarray(base_dense[ids], dtype=np.float32)
        Mb = Mb / np.linalg.norm(Mb, axis=1, keepdims=True).clip(min=1e-9)
        Mm = np.stack([lm[i] for i in ids]).astype(np.float32)
        Mc = np.stack([lc[i] for i in ids]).astype(np.float32)

        rows = []
        for qi in qis:
            q = queries[qi]
            qv = qvecs[qi]
            res = {}
            for name, M in (("base", Mb), ("mean", Mm), ("cls", Mc)):
                order = [ids[i] for i in np.argsort(-(M @ qv))[:10]]
                r, m, nd = score_one(q, order, meta, 10)
                res[name] = {"R": round(r, 4), "MRR": round(m, 4), "nDCG": round(nd, 4)}
            rows.append({"book": book[:30], "q": q["q"][:40], "type": q["type"],
                         "subtype": q["subtype"], "r": res})
            out["detail"].append({"book": book[:30], "q": q["q"][:40], "type": q["type"],
                                  "subtype": q["subtype"],
                                  "base": res["base"], "mean": res["mean"], "cls": res["cls"]})

        def av(k, f):
            return round(sum(r["r"][k][f] for r in rows) / len(rows), 4)

        out["books"][book[:30]] = {
            "n_chunks": len(ids), "n_query": len(rows),
            "base": {f: av("base", f) for f in ("R", "MRR", "nDCG")},
            "mean": {f: av("mean", f) for f in ("R", "MRR", "nDCG")},
            "cls": {f: av("cls", f) for f in ("R", "MRR", "nDCG")},
        }
        print("  %.0fs  R %.3f/%.3f/%.3f  MRR %.3f/%.3f/%.3f"
              % (time.time() - tb,
                 out["books"][book[:30]]["base"]["R"],
                 out["books"][book[:30]]["mean"]["R"],
                 out["books"][book[:30]]["cls"]["R"],
                 out["books"][book[:30]]["base"]["MRR"],
                 out["books"][book[:30]]["mean"]["MRR"],
                 out["books"][book[:30]]["cls"]["MRR"]), flush=True)

    d = out["detail"]
    if d:
        out["overall"] = {"n_query": len(d)}
        for k in ("base", "mean", "cls"):
            out["overall"][k] = {f: round(sum(r[k][f] for r in d) / len(d), 4)
                                 for f in ("R", "MRR", "nDCG")}
        out["overall"]["delta_mean"] = {f: round(out["overall"]["mean"][f] - out["overall"]["base"][f], 4)
                                        for f in ("R", "MRR", "nDCG")}
        out["overall"]["delta_cls"] = {f: round(out["overall"]["cls"][f] - out["overall"]["base"][f], 4)
                                       for f in ("R", "MRR", "nDCG")}
        print("\n[overall] %s" % json.dumps(out["overall"], ensure_ascii=False, indent=1), flush=True)

    io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[save] %s  总耗时 %.0fs" % (OUT, time.time() - t0))


if __name__ == "__main__":
    main()
