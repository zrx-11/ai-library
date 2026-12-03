"""ocr_xiaomi.py — Xiaomi-OCR-0 0.8B 做「图片 → 文本 / LaTeX」

和小米官方一致：基座是 Qwen3.5-0.8B-Base，语言模型 24 层里有 18 层 linear attention
（gated delta net）+ 6 层 full attention，视觉塔是 Qwen3-VL 那套 patch16 + spatial merge 2。
权重 Apache-2.0，bf16 1.67 GB，显存约 1.65 GB。

提示词不是 GLM-OCR 那种短标签，而是一句自然语言。本模块只用三种：
  text     "Extract the text in the image."          整段文字，公式转 LaTeX
  document 官方文档解析提示词，输出 markdown，按阅读顺序
  formula  "Identify the formula in the image and represent it using LATEX format."
  table    "Parse the table in the image into OTSL."

输出习惯用 `\\(...\\)` / `\\[...\\]` 包公式，前端 KaTeX 只认 `$...$` / `$$...$$`，
所以在 _clean() 里统一换掉。

性能提醒：这台机器没装 causal_conv1d 和 flash-linear-attention，
transformers 会打印 "falling back to its reference PyTorch implementation"，
decode 每 token 约 150 ms（GLM-OCR 是 20 ms）。装优化核需要 Triton + CUDA 编译，
暂不做，A/B 时如实记录。

接口与 ocr_vlm.py（GLM-OCR）一致：available() / missing() / ocr(path, mode) / stats()。
import 本模块不碰模型，第一次真识别才 from_pretrained；闲置 300 秒卸掉。
"""
from __future__ import annotations

import gc
import os
import re
import threading
import time
from pathlib import Path

MODEL_DIR = Path(os.environ.get(
    "AILIB_XIAOMI_MODEL",
    str(Path(__file__).resolve().parent / "models" / "Xiaomi-OCR-0")))

IDLE_UNLOAD = int(os.environ.get("AILIB_OCR_IDLE_UNLOAD", "300"))
MAX_SIDE = int(os.environ.get("AILIB_OCR_MAX_SIDE", "1280"))

PROMPTS = {
    "text": "Extract the text in the image.",
    "document": ("Extract all information from the main body of the document image and represent it "
                 "in markdown format, ignoring headers and footers. Tables should be expressed in "
                 "OTSL format, formulas in the document should be represented using LATEX format, "
                 "and the parsing should be organized according to the reading order."),
    "formula": "Identify the formula in the image and represent it using LATEX format.",
    "table": "Parse the table in the image into OTSL.",
}

_model = None
_proc = None
_device = "cpu"
_lock = threading.Lock()
_last_used = 0.0
_last_err = ""
_load_seconds = 0.0
_last_speed = 0.0     # 上次识别的 tok/s，给诊断接口看


def available() -> bool:
    if not MODEL_DIR.exists() or not (MODEL_DIR / "config.json").exists():
        return False
    if not any(MODEL_DIR.glob("*.safetensors")):
        return False
    import importlib.util
    return importlib.util.find_spec("transformers") is not None


def missing() -> str:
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
    global _model, _proc, _device
    _model = None
    _proc = None
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        gc.collect()
    except Exception:
        pass


def _maybe_unload():
    global _model
    if IDLE_UNLOAD > 0 and _model is not None and time.time() - _last_used > IDLE_UNLOAD:
        _release()


def _load() -> bool:
    global _model, _proc, _device, _load_seconds, _last_err
    if _model is not None:
        return True
    t0 = time.time()
    try:
        import torch
        from transformers import AutoModelForMultimodalLM, AutoProcessor

        _device = "cuda" if torch.cuda.is_available() else "cpu"
        dtype = torch.bfloat16 if _device == "cuda" else torch.float32
        _proc = AutoProcessor.from_pretrained(str(MODEL_DIR))
        _model = AutoModelForMultimodalLM.from_pretrained(
            str(MODEL_DIR), dtype=dtype,
            device_map=(_device if _device == "cuda" else None))
        _model.eval()
        _load_seconds = time.time() - t0
        _last_err = ""
        return True
    except Exception as e:
        _last_err = f"{type(e).__name__}: {e}"
        _release()
        return False


def _generate(img, mode: str, max_new_tokens: int) -> str:
    import torch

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

    t0 = time.time()
    with torch.inference_mode():
        out = _model.generate(**inputs, max_new_tokens=max_new_tokens,
                              do_sample=False, use_cache=True)
    global _last_speed
    n_in = inputs["input_ids"].shape[1]
    gen = out[0][n_in:]
    _last_speed = len(gen) / max(time.time() - t0, 0.01)
    return _proc.tokenizer.decode(gen, skip_special_tokens=True)


_TAG = re.compile(r"\s*\\tag\s*\{\s*\d+\s*\}\s*")


def _clean(text: str, mode: str) -> str:
    """把 `\\(...\\)` / `\\[...\\]` 换成 KaTeX 认的 `$...$` / `$$...$$`。"""
    t = (text or "").strip()
    if not t:
        return ""

    # 挡掉模型偶尔补出来的 \tag{1}
    t = _TAG.sub("", t)

    # 成对的分隔符换掉；`\\[2pt]` 这种换行间距前头还有一个反斜杠，别误伤
    t = re.sub(r"(?<!\\)\\\[", "$$", t)
    t = re.sub(r"(?<!\\)\\\]", "$$", t)
    t = re.sub(r"(?<!\\)\\\(", "$", t)
    t = re.sub(r"(?<!\\)\\\)", "$", t)

    # `$` 内侧不要留空格，否则 KaTeX 会按字面吃掉空白
    t = re.sub(r"\$([^$]+)\$", lambda m: "$" + m.group(1).strip() + "$", t)
    t = re.sub(r"\$\$([^$]+)\$\$", lambda m: "$$" + m.group(1).strip() + "$$", t)
    # `$` 挤在一起（模型偶尔连出 `$ $$`）
    t = re.sub(r"\$\s+\$", "$", t)
    t = re.sub(r"\$\$\s+\$\$", "$$", t)
    return t.strip()


def ocr(img_path, mode: str = "text", max_new_tokens: int = 1024) -> str:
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

    return _clean(text, mode)


def stats() -> dict:
    return {
        "available": available(),
        "missing": missing(),
        "model_dir": str(MODEL_DIR),
        "loaded": _model is not None,
        "device": _device,
        "load_seconds": _load_seconds,
        "max_side": MAX_SIDE,
        "idle_unload": IDLE_UNLOAD,
        "tok_per_sec": round(_last_speed, 1),
        "note": "没装 causal_conv1d / flash-linear-attention，linear attention 走参考实现",
        "error": _last_err,
    }
