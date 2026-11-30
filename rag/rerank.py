"""交叉编码器重排（bge-reranker-v2-m3）。"""
import numpy as np
import torch

from . import config


class Reranker:
    def __init__(self, path=None, device="cuda", fp16=True):
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        path = str(path or config.BGE_RERANKER)
        self.device = device
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            path, torch_dtype=torch.float16 if fp16 else torch.float32,
            attn_implementation="sdpa").to(device).eval()

    @torch.no_grad()
    def score(self, query, docs, batch_size=8, max_length=512):
        out = []
        for i in range(0, len(docs), batch_size):
            pairs = [[query, d] for d in docs[i:i + batch_size]]
            enc = self.tok(pairs, padding=True, truncation=True,
                           max_length=max_length, return_tensors="pt").to(self.device)
            logits = self.model(**enc).logits.view(-1).float()
            out.append(torch.sigmoid(logits).cpu().numpy())
        return np.concatenate(out) if out else np.array([])
