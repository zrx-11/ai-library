"""E3：MarginMSE 弱监督蒸馏。

教师 = bge-reranker-v2-m3 的分数（data/train_margin_v2.jsonl 里的 t_pos / t_negs）
学生 = bge-m3 dense（LoRA）

损失：MSE( (s_pos - s_neg), (t_pos - t_neg) )
"""

import io
import json
import pickle
import random
import time
from pathlib import Path

import torch
import torch.nn.functional as F

from . import config
from .finetune import load_model

DATA = Path(__file__).resolve().parent.parent / "data"
TRAIN = DATA / "train_margin_v2.jsonl"
OUT_DIR = config.MODELS / "bge-m3-lora-margin"


def main(epochs=16, batch=4, lr=3e-4, max_neg=3):
    t0 = time.time()
    rows = [json.loads(l) for l in io.open(TRAIN, encoding="utf-8")]
    texts = pickle.load(open(DATA / "corpus" / "chunk_texts.pkl", "rb"))
    print("[data] pairs=%d %.0fs" % (len(rows), time.time() - t0), flush=True)

    tok, model = load_model(lora=True, device="cuda")
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=lr)
    scaler = torch.amp.GradScaler("cuda")
    rng = random.Random(11)

    def enc(txts, max_len):
        b = tok(txts, padding=True, truncation=True, max_length=max_len, return_tensors="pt").to("cuda")
        h = model(**b).last_hidden_state[:, 0]
        return F.normalize(h.float(), dim=-1)

    step = 0
    for ep in range(epochs):
        rng.shuffle(rows)
        for i in range(0, len(rows) - batch + 1, batch):
            b = rows[i:i + batch]
            q_t = [r["q"] for r in b]
            p_t = [texts[r["pos"][0]] for r in b]
            nn = min([len(r["negs"]) for r in b] + [max_neg])
            n_t = [texts[r["negs"][j]] for r in b for j in range(nn)]
            n_dim = nn

            with torch.amp.autocast("cuda", dtype=torch.float16):
                q = enc(q_t, 256)
                p = enc(p_t, 320)
                n = enc(n_t, 320).view(len(b), n_dim, -1)
                s_pos = (q * p).sum(-1, keepdim=True)
                s_neg = torch.einsum("bd,bnd->bn", q, n)
                t_pos = torch.tensor([[r["t_pos"]] for r in b], device="cuda", dtype=torch.float32)
                t_neg = torch.tensor([[r["t_negs"][j] for j in range(nn)] for r in b], device="cuda", dtype=torch.float32)
                loss = F.mse_loss(s_pos - s_neg, t_pos - t_neg)
            opt.zero_grad()
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            step += 1
            if step % 20 == 0:
                print("  ep%d step%d loss=%.4f %.0fs" % (ep + 1, step, loss.item(), time.time() - t0), flush=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(OUT_DIR)
    print("[saved] %s  steps=%d  %.0fs" % (OUT_DIR, step, time.time() - t0))


if __name__ == "__main__":
    main()

