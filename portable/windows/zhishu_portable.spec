# -*- mode: python ; coding: utf-8 -*-
# 知枢个人书库 · Windows 便携版（PyInstaller onedir）
# 说明：轻量模式（不打包 OCR/向量模型/个人数据），首次启动自动播种 13 本公版古籍。
import os
from pathlib import Path

REPO = Path(SPEC).resolve().parents[2]
AI = REPO
ICON = REPO / "portable" / "icon" / "zhishu.ico"

a = Analysis(
    [str(AI / "portable_server.py")],
    pathex=[str(AI)],
    binaries=[],
    datas=[
        (str(AI / "templates"), "templates"),
        (str(AI / "static"), "static"),
        (str(AI / "classics"), "classics"),
        (str(AI / "arXiv_ids.csv"), "."),
    ],
    hiddenimports=[
        "soupsieve",
        "lxml._elementpath",
        "lxml.html",
        "lxml.etree",
        "mammoth.transforms",
        "ebooklib",
        "ebooklib.epub",
        "wechat_article_parser",
        "markdownify",
        "charset_normalizer.md__mypyc",
        "segno",
        "pymupdf",
        "PIL",
        "PIL.Image",
        "openai",
        "werkzeug.serving",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # 轻量版刻意排除：OCR（pix2tex/GLM）、本地向量检索、训练依赖
        "torch", "torchvision", "torchaudio", "transformers", "accelerate", "peft",
        "pix2tex", "cv2", "timm", "einops", "munch", "entmax", "albumentations",
        "sympy", "scipy", "pandas", "x_transformers", "tokenizers", "safetensors",
        "chromadb", "fastembed", "onnxruntime", "f2", "streamlit", "tkinter",
        "matplotlib", "faiss", "sklearn", "sentence_transformers", "rag",
        "IPython", "pytest", "pip", "wheel", "setuptools", "notebook", "jupyter",
        "pymupdf_layout", "pymupdf4llm",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="知枢书库",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,              # 显示启动地址与日志；关闭窗口即停止
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON) if ICON.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="知枢书库",
)