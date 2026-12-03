"""problems.py — 题目识别（OCR）
使用 pix2tex（LaTeX-OCR）预训练模型：图片 → LaTeX。
懒加载设计：import 本模块不加载任何模型（避免拖慢应用/exe 启动），
首次调用 ocr_latex 时才实例化模型并加载权重（约 30~60 秒，仅一次）。
可选依赖：pip install "pix2tex[gui]"（首次运行会自动下载模型权重）。
本模块做了容错：未安装时给出明确提示，不影响书库其他功能。"""
import importlib.util
from pathlib import Path

_ocr = None            # LatexOCR 实例（懒加载）
_OCR_STATE = None      # None=未尝试 / True=模型已加载 / False=确认不可用
_ERR = ""

# pix2tex 0.1.4 的依赖表里没有 torchvision，可 pix2tex.cli 一 import 就要它，
# 结果就是「pip 说装好了、页面显示可用、一点就报 No module named 'torchvision'」。
# 所以这里按真实 import 链查，缺哪个都算不可用。
_DEPS = ("pix2tex", "torchvision")

def _missing_deps():
    """只查模块在不在，不 import（不拖慢页面）。返回缺的模块名列表。"""
    return [m for m in _DEPS if importlib.util.find_spec(m) is None]

def ocr_missing():
    """给页面/接口用：缺哪些依赖，齐全时返回空列表。"""
    return _missing_deps()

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
    """依赖齐全才算可用（不加载权重，模型首次调用时才起）。"""
    global _OCR_STATE, _ERR
    if _OCR_STATE is False:      # 之前实例化失败过，不再重复试
        return False
    if _ocr is not None:         # 模型已经在内存里
        return True
    miss = _missing_deps()
    if miss:
        _ERR = "缺少依赖：" + "、".join(miss)
        return False
    return True

def ocr_latex(img_path):
    """图片路径 → LaTeX。首次调用会加载模型（慢，仅一次）。"""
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
