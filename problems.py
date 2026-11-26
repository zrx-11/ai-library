"""problems.py — 题目识别（OCR）
使用 pix2tex（LaTeX-OCR）预训练模型：图片 → LaTeX。
懒加载设计：import 本模块不加载任何模型（避免拖慢应用/exe 启动），
首次调用 ocr_latex 时才实例化模型并加载权重（约 30~60 秒，仅一次）。
可选依赖：pip install "pix2tex[gui]"（首次运行会自动下载模型权重）。
本模块做了容错：未安装时给出明确提示，不影响书库其他功能。"""
from pathlib import Path

_ocr = None            # LatexOCR 实例（懒加载）
_OCR_STATE = None      # None=未尝试 / True=可用 / False=不可用
_ERR = ""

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
    """仅检查是否已安装（不加载权重）。"""
    global _OCR_STATE
    if _OCR_STATE is None:
        try:
            import pix2tex
            _OCR_STATE = True
        except Exception:
            _OCR_STATE = False
    return _OCR_STATE

def ocr_latex(img_path):
    """图片路径 → LaTeX。首次调用会加载模型（慢，仅一次）。"""
    if not _ensure():
        raise RuntimeError(
            "OCR 不可用。请安装：pip install \"pix2tex[gui]\"（首次运行会自动下载模型权重）。"
            f"\n失败原因：{_ERR}")
    from PIL import Image
    # pix2tex 0.1.4 的 __call__ 需要 PIL.Image（传路径字符串会报 'str' has no attribute 'copy'）
    im = Image.open(img_path).convert("RGB")
    return _ocr(im)
