"""problems.py — 题目识别（OCR）

两个后端，选一个用：

1. GLM-OCR 0.9B（见 ocr_vlm.py）：智谱 2026 年开源的 OCR 专用多模态模型（MIT），
   整张题目截图进去，按提示词出文本 / LaTeX / 表格。能认中文题干夹公式，
   实测 4 张公式图全对，中文混排题块也正确。
2. pix2tex：只认纯公式图，出 LaTeX。模型小、装起来简单，但整题丢进去就是乱码，
   单张公式也常把 a/c/d 认成 partial/C/Q。留作兜底。

选择顺序由 AILIB_OCR_BACKEND 控制：auto（默认，模型在就用 GLM-OCR）/ vlm / pix2tex。

懒加载设计：import 本模块不加载任何模型，第一次调用 ocr_latex 时才起。
本模块做容错：后端不可用时给出明确提示，不影响书库其他功能。
"""
import os
import importlib.util
from pathlib import Path

_backend_env = (os.environ.get("AILIB_OCR_BACKEND") or "auto").strip().lower()

_ocr = None            # pix2tex 的 LatexOCR 实例（懒加载）
_OCR_STATE = None      # None=未尝试 / True=模型已加载 / False=确认不可用
_ERR = ""

# pix2tex 0.1.4 的依赖表里没有 torchvision，可 pix2tex.cli 一 import 就要它，
# 结果就是「pip 说装好了、页面显示可用、一点就报 No module named 'torchvision'」。
# 所以这里按真实 import 链查，缺哪个都算不可用。
_DEPS = ("pix2tex", "torchvision")


def _missing_deps():
    """只查模块在不在，不 import（不拖慢页面）。返回缺的模块名列表。"""
    return [m for m in _DEPS if importlib.util.find_spec(m) is None]


def ocr_backend():
    """当前会用哪个后端：'vlm' 或 'pix2tex'。"""
    if _backend_env == "pix2tex":
        return "pix2tex"
    if _backend_env == "vlm":
        return "vlm"
    try:
        import ocr_vlm
        if ocr_vlm.available():
            return "vlm"
    except Exception:
        pass
    return "pix2tex"


def ocr_name():
    """给人看的名字，页面上显示用。"""
    return "GLM-OCR 0.9B" if ocr_backend() == "vlm" else "pix2tex"


# ---------- GLM-OCR / VLM 后端 ----------

def _vlm_available():
    try:
        import ocr_vlm
        if ocr_vlm.available():
            return True, ""
        return False, "GLM-OCR 不可用：" + ocr_vlm.missing()
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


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
        from PIL import Image
        _ocr = LatexOCR()
        _OCR_STATE = True
        return True
    except Exception as e:
        _OCR_STATE = False
        _ERR = f"{type(e).__name__}: {e}"
        return False


def ocr_available():
    """后端能跑才算可用（不加载模型）。"""
    global _OCR_STATE, _ERR
    if ocr_backend() == "vlm":
        ok, why = _vlm_available()
        if not ok:
            _ERR = why
        return ok
    if _OCR_STATE is False:      # 之前实例化失败过，不再重复试
        return False
    if _ocr is not None:         # 模型已经在内存里
        return True
    miss = _missing_deps()
    if miss:
        _ERR = "缺少依赖：" + "、".join(miss)
        return False
    return True


def ocr_missing():
    """给页面/接口用：缺什么，齐全时返回空列表。"""
    if ocr_backend() == "vlm":
        ok, why = _vlm_available()
        return [] if ok else [why]
    return _missing_deps()


def ocr_latex(img_path, mode=None):
    """图片路径 → LaTeX / 文本。首次调用会加载模型（慢，仅一次）。"""
    if ocr_backend() == "vlm":
        import ocr_vlm
        return ocr_vlm.ocr(img_path, mode=mode or os.environ.get("AILIB_OCR_MODE", "text"))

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
