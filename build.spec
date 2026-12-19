# -*- mode: python ; coding: utf-8 -*-
# 个人书库 exe 打包配置（PyInstaller）— OCR 全量版
# 用法（在项目目录，已建 venv 并装好依赖）：
#   .\venv\Scripts\pyinstaller.exe build.spec --noconfirm
# 说明：
#  - 模板/静态/OCR 权重打包进 _MEIPASS（只读）；数据（data/）运行时自动创建在 exe 同目录（可写）
#  - 本版包含 pix2tex OCR（torch CPU）；排除 chromadb/fastembed(Agent 降级 L1)、f2(番茄降级)
#  - pathex 已相对化：在任何路径 clone 后都能直接打包，无需改路径

from pathlib import Path

# SPEC 是 PyInstaller 内置变量：当前 spec 文件的完整路径 → 项目根目录
ROOT = str(Path(SPEC).resolve().parent)
VENV = str(Path(ROOT) / "venv")

a = Analysis(
    ['app.py'],
    pathex=[ROOT],
    binaries=[],
    datas=[
        ('templates', 'templates'),
        ('static', 'static'),
        ('arXiv_ids.csv', '.'),
        (rf'{VENV}\Lib\site-packages\pix2tex\model\checkpoints', 'pix2tex/model/checkpoints'),
        (rf'{VENV}\Lib\site-packages\pix2tex\model\settings', 'pix2tex/model/settings'),
        (rf'{VENV}\Lib\site-packages\pix2tex\model\dataset', 'pix2tex/model/dataset'),
    ],
    hiddenimports=[
        'soupsieve',
        'lxml._elementpath',
        'mammoth.transforms',
        'ebooklib',
        'wechat_article_parser',
        'markdownify',
        'charset_normalizer.md__mypyc',
        # OCR 依赖链
        'pix2tex',
        'PIL', 'torch', 'torchvision', 'cv2', 'timm', 'einops', 'munch', 'entmax',
        'albumentations', 'sympy', 'pandas', 'scipy', 'numpy',
        'x_transformers', 'transformers', 'tokenizers', 'safetensors',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        'chromadb', 'fastembed', 'onnxruntime', 'f2',
        'streamlit', 'tkinter', 'matplotlib',
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ai-library',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,           # 保留控制台窗口：显示启动地址/日志
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
