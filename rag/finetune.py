"""弱监督 LoRA 微调 bge-m3：书名、章节标题、相邻块三种正样本。"""
import json
import random
import re

import torch
import torch.nn.functional as F

from . import config

CH = re.compile(r"第[一二三四五六七八九十百零〇\d]{1,4}[章节篇]")


def build_pairs(limit_per_book=40, seed=7):
    rng = random.Random(seed)
    chunks = [json.loads(l) for l in open(config.CHUNKS, encoding="utf-8")]
    by_book = {}
    for c in chunks:
        by_book.setdefault(c["book"], []).append(c)

    pairs = []
    for book, items in by_book.items():
        if len(items) < 4:
            continue
        name = book.split("-")[0][:24]
        if len(name) < 4:
            continue
        # 1) 书名 -> 该书任意块
        for _ in range(min(limit_per_book // 4, 8)):
            pairs.append((name, rng.choice(items)["text"]))
        # 2) 章节标题 -> 该章块
        chaps = {}
        for it in items:
            if CH.match(it["chapter"]):
                chaps.setdefault(it["chapter"], []).append(it)
        for chap, its in list(chaps.items())[:10]:
            title = f"{name} {chap}"[:40]
            pairs.append((title, rng.choice(its)["text"]))
        # 3) 相邻块：前块结尾 120 字 -> 后块
        for i in range(0, len(items) - 1, max(1, len(items) // 10)):
            a, b = items[i]["text"], items[i + 1]["text"]
            if len(a) > 150 and len(b) > 150:
                pairs.append((a[-160:], b))
    print(f"[pairs] {len(pairs)}")
    return pairs


def load_model(path=None, lora=True, device="cuda"):
    from transformers import AutoModel, AutoTokenizer

    path = str(path or config.BGE_M3)
    tok = AutoTokenizer.from_pretrained(path)
    model = AutoModel.from_pretrained(path, torch_dtype=torch.float16)
    if lora:
        from peft import LoraConfig, get_peft_model

        cfg = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05,
                         target_modules=["query", "key", "value"],
                         bias="none", task_type="FEATURE_EXTRACTION")
        model = get_peft_model(model, cfg)
        model.print_trainable_parameters()
    return tok, model.to(device)


def encode(tok, model, texts, max_len=512, batch=16):
    outs = []
    model.eval()
    with torch.no_grad():
        for i in range(0, len(texts), batch):
            b = tok(texts[i:i + batch], padding=True, truncation=True,
                    max_length=max_len, return_tensors="pt").to(model.device)
            h = model(**b).last_hidden_state[:, 0]
            outs.append(F.normalize(h.float(), dim=-1))
    return torch.cat(outs)


def train(pairs, epochs=1, batch=16, lr=3e-4, max_steps=None, device="cuda", out_dir=None):
    tok, model = load_model(lora=True, device=device)
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=lr)
    scaler = torch.amp.GradScaler("cuda")
    step = 0
    for ep in range(epochs):
        random.shuffle(pairs)
        for i in range(0, len(pairs) - batch, batch):
            qs, ds = zip(*pairs[i:i + batch])
            q = tok(list(qs), padding=True, truncation=True, max_length=256, return_tensors="pt").to(device)
            d = tok(list(ds), padding=True, truncation=True, max_length=512, return_tensors="pt").to(device)
            with torch.amp.autocast("cuda", dtype=torch.float16):
                qh = model(**q).last_hidden_state[:, 0]
                dh = model(**d).last_hidden_state[:, 0]
                qh = F.normalize(qh.float(), dim=-1)
                dh = F.normalize(dh.float(), dim=-1)
                logits = qh @ dh.T / 0.05
                loss = F.cross_entropy(logits, torch.arange(qh.size(0), device=device))
            opt.zero_grad()
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            step += 1
            if step % 20 == 0:
                print(f"  step {step} loss {loss.item():.4f}", flush=True)
            if max_steps and step >= max_steps:
                break
        if max_steps and step >= max_steps:
            break
    if out_dir:
        model.save_pretrained(out_dir)
        print("saved", out_dir)
    return tok, model


if __name__ == "__main__":
    import sys

    steps = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    pairs = build_pairs()
    train(pairs, epochs=1, batch=12, max_steps=steps,
          out_dir=str(config.MODELS / "bge-m3-lora"))
