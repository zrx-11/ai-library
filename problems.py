"""problems.py — 题目识别（OCR）

三个后端，页面上可以选：

1. GLM-OCR 0.9B（ocr_vlm.py）：智谱 2026 年开源的 OCR 专用多模态模型（MIT）。
   整张题目截图进去，按提示词出文本 / LaTeX / 表格。能认中文题干夹公式，
   本机实测 8 张公式图全对，中文混排题块也正确，20 ms/token。
2. Xiaomi-OCR-0 0.8B（ocr_xiaomi.py）：小米 2026 年 10 月开源（Apache-2.0），
   基座 Qwen3.5-0.8B。官方榜 OmniDocBench v1.6 96.83、Real5 95.24，是这个量级里分数最高的。
   本机 decode 约 150 ms/token（没装 causal_conv1d / flash-linear-attention）。
3. pix2tex：只认纯公式图，出 LaTeX。模型小、装起来简单，但整题丢进去就是乱码，
   单张公式也常把 a/c/d 认成 partial/C/Q。留作兜底。

默认后端由 AILIB_OCR_BACKEND 控制：auto（默认，GLM-OCR 在就用它，其次 Xiaomi，最后 pix2tex）
/ glm / xiaomi / pix2tex。前端上传时传 engine 参数可以临时指定，不改环境变量。

懒加载设计：import 本模块不加载任何模型，第一次调用 ocr_latex 时才起。
本模块做容错：后端不可用时给出明确提示，不影响书库其他功能。
"""
import importlib.util
import os

import lightweight

_backend_env = (os.environ.get("AILIB_OCR_BACKEND") or "auto").strip().lower()


def _is_off() -> bool:
    return lightweight.enabled() or _backend_env == "off"

_ocr = None            # pix2tex 的 LatexOCR 实例（懒加载）
_OCR_STATE = None      # None=未尝试 / True=模型已加载 / False=确认不可用
_ERR = ""

# 后端表：key -> (模块名, 显示名)
_BACKENDS = {
    "glm": ("ocr_vlm", "GLM-OCR 0.9B"),
    "xiaomi": ("ocr_xiaomi", "Xiaomi-OCR-0 0.8B"),
    "pix2tex": (None, "pix2tex"),
}
_ORDER = ("glm", "xiaomi", "pix2tex")     # auto 时的优先级

# pix2tex 0.1.4 的依赖表里没有 torchvision，可 pix2tex.cli 一 import 就要它，
# 结果就是「pip 说装好了、页面显示可用、一点就报 No module named 'torchvision'」。
_DEPS = ("pix2tex", "torchvision")


def _missing_deps():
    """只查模块在不在，不 import（不拖慢页面）。返回缺的模块名列表。"""
    return [m for m in _DEPS if importlib.util.find_spec(m) is None]


_IMPORT_ERR = {}


def _module(key):
    """按 key 拿后端模块；没这个 key 或 import 失败返回 None。"""
    name = _BACKENDS.get(key, (None, ""))[0]
    if not name:
        return None
    try:
        return importlib.import_module(name)
    except Exception as e:
        _IMPORT_ERR[key] = f"{type(e).__name__}: {e}"
        return None


def backend_available(key: str) -> bool:
    if _is_off():
        return False
    if key == "pix2tex":
        if _OCR_STATE is False:
            return False
        if _ocr is not None:
            return True
        return not _missing_deps()
    mod = _module(key)
    return bool(mod and mod.available())


def ocr_backend():
    """这次会用哪个后端（按环境变量或优先级挑）。"""
    if _is_off():
        return "off"
    if _backend_env in _BACKENDS:
        return _backend_env
    for key in _ORDER:
        if backend_available(key):
            return key
    return "pix2tex"


def ocr_name(backend=None):
    """给人看的名字，页面上显示用。"""
    key = backend or ocr_backend()
    if key == "off":
        return "轻量模式（未启用本地 OCR）"
    return _BACKENDS.get(key, (None, "pix2tex"))[1]


def list_backends():
    """前端下拉框用：每个后端能不能跑、缺什么。"""
    if _is_off():
        return []
    out = []
    for key in _ORDER:
        ok = backend_available(key)
        out.append({
            "key": key,
            "name": _BACKENDS[key][1],
            "available": ok,
            "missing": "" if ok else _missing_text(key),
        })
    return out


def _missing_text(key: str) -> str:
    if _is_off():
        return "轻量模式已关闭本地 OCR 模型"
    if key == "pix2tex":
        miss = _missing_deps()
        return ("缺少依赖：" + "、".join(miss)) if miss else ""
    mod = _module(key)
    if mod is None:
        return "模块 import 失败：" + _IMPORT_ERR.get(key, "未知原因")
    try:
        return mod.missing()
    except Exception as e:
        return f"{type(e).__name__}: {e}"


# ---------- pix2tex 后端 ----------

def _ensure():
    """首次调用时实例化模型；返回是否可用。"""
    global _ocr, _OCR_STATE, _ERR
    if _ocr is not None:
        return True
    if _OCR_STATE is False:   # 之前尝试失败，不再重复加载
        return False
    try:
        from pix2tex.cli import LatexOCR
        _ocr = LatexOCR()
        _OCR_STATE = True
        return True
    except Exception as e:
        _OCR_STATE = False
        _ERR = f"{type(e).__name__}: {e}"
        return False


def ocr_available(backend=None):
    """后端能跑才算可用（不加载模型）。"""
    return backend_available(backend or ocr_backend())


def ocr_missing(backend=None):
    """给页面/接口用：缺什么，齐全时返回空列表。"""
    key = backend or ocr_backend()
    if backend_available(key):
        return []
    text = _missing_text(key)
    return [text] if text else []


def ocr_latex(img_path, mode=None, backend=None):
    """图片路径 → LaTeX / 文本。首次调用会加载模型（慢，仅一次）。"""
    if _is_off():
        raise RuntimeError("轻量模式已关闭本地 OCR 模型；图片已存档，如需识别请接远程视觉 API")
    key = backend or ocr_backend()
    if key != "pix2tex":
        mod = _module(key)
        if mod is None:
            raise RuntimeError(f"OCR 后端 {key} 的模块没能 import")
        return mod.ocr(img_path, mode=mode or os.environ.get("AILIB_OCR_MODE", "text"))

    if not _ensure():
        miss = _missing_deps()
        raise RuntimeError(
            ("OCR 不可用：缺少 " + "、".join(miss) + "。\n"
             "在项目 venv 里补装（torchvision 版本要跟 torch 对上）：\n"
             "  pip install torchvision --index-url https://download.pytorch.org/whl/cu128")
            if miss else
            ("OCR 模型没能加载。首次运行需要联网下载权重。"
             f"\n失败原因：{_ERR}")
        )
    from PIL import Image
    # pix2tex 0.1.4 的 __call__ 需要 PIL.Image（传路径字符串会报 'str' has no attribute 'copy'）
    im = Image.open(img_path).convert("RGB")
    return _ocr(im)
