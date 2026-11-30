"""bge-m3 三表征编码：直接加载权重，不依赖 FlagEmbedding。

dense 取 [CLS]；稀疏权重由 sparse_linear 作用后按 token 取最大值；
多向量由 colbert_linear 作用后归一化，仅用于重排。
"""
import numpy as np
import torch
import torch.nn.functional as F

from . import config

DIM = 1024


class BGE:
    def __init__(self, path=None, device="cuda", fp16=True, lora_path=None):
        from transformers import AutoModel, AutoTokenizer

        path = str(path or config.BGE_M3)
        self.device = device
        self.dtype = torch.float16 if fp16 else torch.float32
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModel.from_pretrained(path, torch_dtype=self.dtype).to(device).eval()
        if lora_path:
            from peft import PeftModel

            self.model = PeftModel.from_pretrained(self.model, lora_path).merge_and_unload()
            self.model.eval()
        self.sparse = torch.nn.Linear(DIM, 1).to(device)
        self.sparse.load_state_dict(
            torch.load(f"{path}/sparse_linear.pt", map_location="cpu", weights_only=True))
        self.sparse.eval()
        self.colbert = torch.nn.Linear(DIM, DIM).to(device)
        self.colbert.load_state_dict(
            torch.load(f"{path}/colbert_linear.pt", map_location="cpu", weights_only=True))
        self.colbert.eval()
        self.dim = DIM

    @staticmethod
    def _agg_lex(ids, weights):
        """同一 token 出现多次取最大权重，丢弃 special token。"""
        uq, inv = np.unique(ids, return_inverse=True)
        out = np.zeros(len(uq), dtype=np.float32)
        np.maximum.at(out, inv, weights)
        keep = (uq > 2) & (out > 0)
        return {str(int(t)): float(w) for t, w in zip(uq[keep], out[keep]) if w > 0}

    def encode(self, texts, batch_size=24, max_length=512, colbert=False):
        dense_all, lex_all, col_all = [], [], []
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            enc = self.tok(batch, padding=True, truncation=True,
                           max_length=max_length, return_tensors="pt").to(self.device)
            with torch.no_grad():
                h = self.model(**enc).last_hidden_state
                d = F.normalize(h[:, 0].float(), dim=-1)
                sw = F.relu(self.sparse(h.float())).squeeze(-1)
                if colbert:
                    cm = F.normalize(self.colbert(h.float()), dim=-1)
            dense_all.append(d.cpu().numpy())
            ids = enc["input_ids"].cpu().numpy()
            sws = sw.cpu().numpy()
            for j in range(len(batch)):
                lex_all.append(self._agg_lex(ids[j], sws[j]))
            if colbert:
                col_all.extend(cm.cpu().numpy())
        dense = np.concatenate(dense_all, axis=0).astype(np.float32)
        if colbert:
            return dense, lex_all, col_all
        return dense, lex_all

    def encode_queries(self, queries, batch_size=16):
        return self.encode(queries, batch_size=batch_size, max_length=256)
