"""ocr_vlm.py — GLM-OCR 0.9B 做「图片 → 文本 / LaTeX」

为什么不是 pix2tex：
- pix2tex 只认**纯公式图**。整道题（中文题干 + 公式 + 表格）丢进去就是乱码，
  实测 4 张干净公式图只对 1 张（a 认成 partial、c/d 认成 C/Q）。
- GLM-OCR 是智谱 2026 年开源的 0.9B OCR 专用多模态模型（MIT），
  OmniDocBench V1.5 综合 94.62、UniMERNet 公式 96.5，整图进、按提示词出文本/公式/表格。
  官方提示词固定：`Text Recognition:` / `Formula Recognition:` / `Table Recognition:`。

两个坑，都在本模块里补掉了（详见 docs/实验记录/22_GLM-OCR接入.md）：

1. `patch_embed` 是个 `Conv3d(3→1024, kernel=(2,14,14), stride 同)`。
   在 Windows + cuDNN + sm_120 上这一步要 8.7 秒，而后面 24 个 transformer 块总共 10 毫秒。
   因为核大小等于步长，它等价于一次矩阵乘，这里换成 matmul，8.7 秒 → 0.2 毫秒。
2. transformers 5.24.1 的 `generate()` 对 glm_ocr 这个 mrope 架构没接上 KV cache，
   每生成一个 token 都要重算整段前缀（1038 token 的图 1.9 秒/token，一张全屏图两分钟）。
   这里自己写带 DynamicCache 的贪心解码，20 毫秒/token。

加载方式和 problems.py 一致：import 本模块不碰模型，第一次真识别才 from_pretrained。
权重 2.53 GB（bf16），显存约 2.4 GB。闲置一段时间会自己卸掉，把显存还回去。
"""
from __future__ import annotations

import gc
import os
import re
import threading
import time
from pathlib import Path

# 模型目录，可用环境变量覆盖
MODEL_DIR = Path(os.environ.get(
    "AILIB_OCR_MODEL",
    str(Path(__file__).resolve().parent / "models" / "GLM-OCR")))

# 闲置多少秒后卸模型（0 = 不卸）。8G 显存的机器上卸掉更省心。
IDLE_UNLOAD = int(os.environ.get("AILIB_OCR_IDLE_UNLOAD", "300"))

# 长边超过这个值先缩小：patch 数量直接决定 prefill 时间，翻拍照动辄 4000px
MAX_SIDE = int(os.environ.get("AILIB_OCR_MAX_SIDE", "1280"))

# 长边小于这个值先放大：模型视觉侧按 28×28 一格，太小的图分不到几个 token。
# 实测 235×192 的公式图直接认成 "$"，放到 480 以上才对。
MIN_SIDE = int(os.environ.get("AILIB_OCR_MIN_SIDE", "480"))

PROMPTS = {
    "formula": "Formula Recognition:",   # 纯公式 → LaTeX
    "text": "Text Recognition:",         # 整段文字，行内公式也会转 LaTeX
    "table": "Table Recognition:",       # 表格 → HTML
}

_model = None
_proc = None
_device = "cpu"
_dtype = None
_lock = threading.Lock()      # 显存只有一份，进来排队
_last_used = 0.0
_last_err = ""
_load_seconds = 0.0
_patched = False


def available() -> bool:
    """依赖和权重都在，才算可用。只查文件与模块，不加载。"""
    if not MODEL_DIR.exists() or not (MODEL_DIR / "config.json").exists():
        return False
    if not any(MODEL_DIR.glob("*.safetensors")):
        return False
    import importlib.util
    return importlib.util.find_spec("transformers") is not None


def missing() -> str:
    """不可用时说明缺什么，给页面直接显示。"""
    if not MODEL_DIR.exists():
        return f"没下模型（{MODEL_DIR}）"
    if not (MODEL_DIR / "config.json").exists():
        return "模型目录里没有 config.json（没下完？）"
    if not any(MODEL_DIR.glob("*.safetensors")):
        return "模型目录里没有 *.safetensors 权重（没下完？）"
    import importlib.util
    if importlib.util.find_spec("transformers") is None:
        return "transformers 没装"
    return ""


def _release():
    """把模型和显存还回去。"""
    global _model, _proc, _device
    _model = None
    _proc = None
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass
    gc.collect()


def _maybe_unload():
    if IDLE_UNLOAD > 0 and _model is not None and time.time() - _last_used > IDLE_UNLOAD:
        _release()


def _patch_patch_embed(model):
    """把视觉塔的 Conv3d 换成等价 matmul。

    Conv3d 的 kernel=(2,14,14)、stride 同核，窗口互不重叠：
    out[n, o] = sum_{c,k} w[o, c*2*14*14 + k] * x[n, c*2*14*14 + k] + b[o]
    也就是一次 (N, 588) @ (588, 1024) 的矩阵乘。数值上余弦相似度 0.999997。
    """
    pe = model.model.visual.patch_embed

    def fast_forward(hidden_states):
        dt = pe.proj.weight.dtype
        h = hidden_states.view(-1, pe.in_channels, pe.temporal_patch_size,
                               pe.patch_size, pe.patch_size)
        h = h.flatten(1).to(dt)
        w = pe.proj.weight.view(pe.embed_dim, -1)
        return (h @ w.t() + pe.proj.bias).view(-1, pe.embed_dim)

    pe.forward = fast_forward


def _load():
    """首次调用时把模型搬进显存。失败会把原因留在 _last_err。"""
    global _model, _proc, _device, _dtype, _last_err, _load_seconds, _patched
    if _model is not None:
        return True
    t0 = time.time()
    try:
        import torch
        from transformers import AutoProcessor, AutoModelForMultimodalLM

        use_cuda = torch.cuda.is_available()
        _device = "cuda" if use_cuda else "cpu"
        _dtype = torch.bfloat16 if use_cuda else torch.float32

        _proc = AutoProcessor.from_pretrained(str(MODEL_DIR))
        kw = {"dtype": _dtype, "low_cpu_mem_usage": True}
        if use_cuda:
            kw["device_map"] = "cuda"
        _model = AutoModelForMultimodalLM.from_pretrained(str(MODEL_DIR), **kw)
        if not use_cuda:
            _model.to(_device)
        _model.eval()

        _patch_patch_embed(_model)
        _patched = True

        _load_seconds = round(time.time() - t0, 1)
        _last_err = ""
        return True
    except Exception as e:
        _release()
        _last_err = f"{type(e).__name__}: {e}"
        return False


def _clean(text: str, mode: str) -> str:
    """去掉模型偶尔带的代码块外壳和 $ 包裹。

    注意 tokenizer 解码会在两个连续 `$` 之间插空格，`$$` 会变成 `$ $`，
    到这里不合并的话，存进库里的文本就是三个美元符号、KaTeX 直接报错。
    """
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        if t.rstrip().endswith("```"):
            t = t.rstrip()[:-3]
    t = t.strip()

    # `$ $` → `$$`
    t = re.sub(r"\$\s*\$", "$$", t)
    # 以 $$ 开头却没配上结尾的，补齐（结尾只差一个 $ 就补一个，别补成 $$$）
    if t.startswith("$$") and not t.rstrip().endswith("$$"):
        t = t.rstrip()
        t += "$" if t.endswith("$") else "$$"

    if mode == "formula":
        if t.startswith("$$") and t.endswith("$$") and len(t) > 4:
            t = t[2:-2]
        elif t.startswith("$") and t.endswith("$") and len(t) > 2:
            t = t[1:-1]
    return t.strip()


def _eos_ids():
    eos = _model.generation_config.eos_token_id
    if eos is None:
        return set()
    if isinstance(eos, int):
        return {eos}
    return set(eos)


def _generate(img, mode: str, max_new_tokens: int) -> str:
    """带 KV cache 的贪心解码。

    不用 model.generate()：transformers 5.24.1 对 glm_ocr 没接上缓存，
    每步重算全长前缀，慢 20 倍以上。

    必须整段套 torch.inference_mode()：不加的话 autograd 会把 24 层的中间激活
    全留在计算图里，2036 token 的长截图 prefill 直接涨到 14 GB 爆显存
    （短图看不出来，长图必崩）。
    """
    import torch
    from transformers import DynamicCache

    prompt = PROMPTS.get(mode, PROMPTS["text"])
    messages = [{
        "role": "user",
        "content": [
            {"type": "image", "image": img},
            {"type": "text", "text": prompt},
        ],
    }]
    inputs = _proc.apply_chat_template(
        messages, add_generation_prompt=True, tokenize=True,
        return_dict=True, return_tensors="pt")
    inputs = {k: (v.to(_device) if torch.is_tensor(v) else v) for k, v in inputs.items()}

    eos = _eos_ids()
    cache = DynamicCache()
    with torch.inference_mode():
        out = _model(**inputs, cache=cache, use_cache=True)
        n = inputs["input_ids"].shape[1]
        nxt = out.logits[:, -1, :].argmax(-1, keepdim=True)
        ids = [nxt.item()]
        if nxt.item() in eos:
            return ""

        for i in range(max_new_tokens - 1):
            step = {
                "input_ids": nxt,
                "cache": cache,
                "use_cache": True,
                "attention_mask": torch.ones((1, n + i + 1), dtype=torch.long, device=_device),
                "position_ids": torch.full((1, 1), n + i, dtype=torch.long, device=_device),
            }
            out = _model(**step)
            nxt = out.logits[:, -1, :].argmax(-1, keepdim=True)
            ids.append(nxt.item())
            if nxt.item() in eos:
                break

    return _proc.tokenizer.decode(ids, skip_special_tokens=True)


def ocr(img_path, mode: str = "text", max_new_tokens: int = 1024) -> str:
    """图片路径 → LaTeX / 文本。首次调用会加载模型，约 2–5 秒（本地权重）。"""
    global _last_used
    if not available():
        raise RuntimeError("OCR 模型不可用：" + missing())

    from PIL import Image

    with _lock:
        _maybe_unload()
        if not _load():
            raise RuntimeError("OCR 模型加载失败：" + _last_err)

        im = Image.open(img_path)
        if im.mode != "RGB":
            im = im.convert("RGB")
        if MAX_SIDE > 0 and max(im.size) > MAX_SIDE:
            r = MAX_SIDE / max(im.size)
            im = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))),
                           Image.LANCZOS)
        elif MIN_SIDE > 0 and max(im.size) < MIN_SIDE:
            r = MIN_SIDE / max(im.size)
            im = im.resize((int(im.width * r), int(im.height * r)), Image.LANCZOS)

        try:
            text = _generate(im, mode, max_new_tokens)
        except Exception as e:
            import torch
            if isinstance(e, torch.cuda.OutOfMemoryError):
                torch.cuda.empty_cache()
                w, h = im.size
                im = im.resize((max(1, w // 2), max(1, h // 2)))
                text = _generate(im, mode, max_new_tokens)
            else:
                raise
        finally:
            _last_used = time.time()

    out = _clean(text, mode)

    # 纯公式细长条（比如截下来的一行积分式）用 Text Recognition: 会只吐一个 "$"，
    # 换 Formula Recognition: 就对了。判据：清理后几乎没有内容。
    if mode == "text" and len(out.strip("$ \n\t")) < 4:
        with _lock:
            alt = _clean(_generate(im, "formula", max_new_tokens), "formula")
        if len(alt.strip("$ \n\t")) >= 4:
            out = alt

    return out


def stats() -> dict:
    """给诊断接口用。"""
    return {
        "available": available(),
        "missing": missing(),
        "model_dir": str(MODEL_DIR),
        "loaded": _model is not None,
        "device": _device,
        "load_seconds": _load_seconds,
        "patched_patch_embed": _patched,
        "max_side": MAX_SIDE,
        "min_side": MIN_SIDE,
        "idle_unload": IDLE_UNLOAD,
        "error": _last_err,
    }
