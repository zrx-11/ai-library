"""E4：重排器 LoRA 弱监督微调 + 90 条评测。

监督信号用教师（零样本 bge-reranker）自己的分数做 soft label：
    loss = MSE(sigmoid(student_logit), teacher_score)
比硬 0/1 标签稳，因为教师的相对排序比"正负二值"信息量大。

评测与 E1 同口径：全库融合（BM25 0.6 + dense 0.4）top50 → 重排 → top10，90 条。
"""

import io
import json
import pickle
import time
from collections import defaultdict
from pathlib import Path

import faiss
from . import faiss_io
import numpy as np
import torch
import torch.nn.functional as F

from . import config
from .embedder import BGE
from .evaluate_v3_bm25 import build_index, search as bm25_search
from .search import norm_scores

DATA = Path(__file__).resolve().parent.parent / "data"
IDX = DATA / "index_v2"
TRAIN = DATA / "train_margin_v2.jsonl"
OUT_DIR = config.MODELS / "bge-reranker-lora"
OUT_JSON = DATA / "eval_v3_rerank_ft.json"


def score_one(q, ranking, k=10):
    gold = set(q["gold_chunks"])
    rel = [1 if d in gold else 0 for d in ranking[:k]]
    recall = len([r for r in rel if r]) / max(1, min(len(gold), k))
    mrr = next((1.0 / (i + 1) for i, r in enumerate(rel) if r), 0.0)
    dcg = sum((2 ** r - 1) / np.log2(i + 2) for i, r in enumerate(rel[:k]))
    idcg = sum((2 ** r - 1) / np.log2(i + 2) for i, r in enumerate(sorted(rel, reverse=True)[:k]))
    return recall, mrr, (dcg / idcg if idcg else 0.0)


def build_model(lora=True):
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    from peft import LoraConfig, get_peft_model

    path = str(config.BGE_RERANKER)
    tok = AutoTokenizer.from_pretrained(path)
    model = AutoModelForSequenceClassification.from_pretrained(
        path, torch_dtype=torch.float32, attn_implementation="sdpa")
    if lora:
        cfg = LoraConfig(r=8, lora_alpha=16, lora_dropout=0.05,
                         target_modules=["query", "value"], task_type="SEQ_CLS")
        model = get_peft_model(model, cfg)
        model.print_trainable_parameters()
    return tok, model.to("cuda")


def train(tok, model, rows, texts, epochs=4, batch=8, lr=1e-4):
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=lr)
    scaler = torch.amp.GradScaler("cuda")
    samples = []
    for r in rows:
        samples.append((r["q"], r["pos"][0], r["t_pos"]))
        for n, t in zip(r["negs"], r["t_negs"]):
            samples.append((r["q"], n, t))
    print("[train] pairs=%d" % len(samples), flush=True)
    step = 0
    for ep in range(epochs):
        perm = np.random.permutation(len(samples))
        for i in range(0, len(perm) - batch + 1, batch):
            idx = perm[i:i + batch]
            qs = [samples[j][0] for j in idx]
            ds = [texts[samples[j][1]] for j in idx]
            ts = torch.tensor([samples[j][2] for j in idx], device="cuda", dtype=torch.float32)
            enc = tok([[a, b] for a, b in zip(qs, ds)], padding=True, truncation=True,
                      max_length=320, return_tensors="pt").to("cuda")
            with torch.amp.autocast("cuda", dtype=torch.float16):
                logit = model(**enc).logits.view(-1).float()
                loss = F.mse_loss(torch.sigmoid(logit), ts)
            opt.zero_grad()
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            step += 1
            if step % 20 == 0:
                print("  ep%d step%d loss=%.4f" % (ep + 1, step, loss.item()), flush=True)
    return model


def main(epochs=4, batch=8, lr=1e-4):
    t0 = time.time()
    rows = [json.loads(l) for l in io.open(TRAIN, encoding="utf-8")]
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))

    tok, model = build_model(lora=True)
    model = train(tok, model, rows, texts, epochs=epochs, batch=batch, lr=lr)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(OUT_DIR)
    print("[saved] %s %.0fs" % (OUT_DIR, time.time() - t0), flush=True)

    # ---- 评测 ----
    qs = [json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v3.jsonl", encoding="utf-8")]
    meta = [json.loads(l) for l in io.open(IDX / "meta.jsonl", encoding="utf-8")]
    index = faiss_io.read_index(str(IDX / "dense.faiss"))

    emb = BGE(device="cuda")
    dvs, _ = emb.encode([q["q"] for q in qs], batch_size=16, max_length=128)
    del emb
    torch.cuda.empty_cache()
    post, idf, dl, avgdl = build_index(t0)

    from peft import PeftModel
    model.eval()

    def score_pairs(query, docs, bs=16, ml=448):
        out = []
        for i in range(0, len(docs), bs):
            enc = tok([[query, d] for d in docs[i:i + bs]], padding=True, truncation=True,
                      max_length=ml, return_tensors="pt").to("cuda")
            with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.float16):
                logit = model(**enc).logits.view(-1).float()
            out.append(torch.sigmoid(logit).cpu().numpy())
        return np.concatenate(out) if out else np.array([])

    res = []
    for qi, q in enumerate(qs):
        qv = np.asarray(dvs[qi], dtype="float32").reshape(1, -1)
        faiss.normalize_L2(qv)
        D, I = index.search(qv, 2000)
        dense = {int(i): float(s) for s, i in zip(D[0], I[0])}
        bll = bm25_search(q, post, idf, dl, avgdl, k=3000)
        bm = {i: 1.0 / (j + 1) for j, i in enumerate(bll)}
        dn, bn = norm_scores(dense), norm_scores(bm)
        sc = defaultdict(float)
        for i, v in bn.items():
            sc[i] += 0.6 * v
        for i, v in dn.items():
            sc[i] += 0.4 * v
        ids = [x for x in sorted(sc, key=lambda x: -sc[x])][:50]
        scs = score_pairs(q["q"], [texts[x] for x in ids])
        order = [ids[j] for j in np.argsort(-scs)][:10]
        r, m, n = score_one(q, order)
        res.append({"q": q["q"], "type": q["type"], "R": r, "MRR": m, "nDCG": n})
        if (qi + 1) % 20 == 0:
            print("  eval %d/%d %.0fs" % (qi + 1, len(qs), time.time() - t0), flush=True)

    out = {}
    for g in sorted({r["type"] for r in res}):
        sub = [r for r in res if r["type"] == g]
        out[g] = [round(sum(x["R"] for x in sub) / len(sub), 4),
                  round(sum(x["MRR"] for x in sub) / len(sub), 4), len(sub)]
    out["avg"] = round(sum(r["R"] for r in res) / len(res), 4)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps({"by_type": out, "detail": res}, ensure_ascii=False, indent=2))

    print("\n[90 条，微调重排器]")
    for k, v in out.items():
        print("  %-12s R=%.4f MRR=%.4f n=%s" % (k, v[0], v[1], v[2]) if k != "avg" else "  %-12s R=%.4f" % (k, v))
    print("[done] %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()

