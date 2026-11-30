"""paths.py — 统一数据根目录

三种运行形态共用一份解析逻辑：
- 本地源码运行：项目目录下的 data/
- PyInstaller 打包运行：exe 同目录下的 data/
- 云端部署：环境变量 AILIB_DATA 指向挂载的可写目录（如 /data）

各模块不再各自拼 "data" 路径，统一从这里取，换盘/换部署环境只改一处。
"""
import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    BASE = Path(sys.executable).parent
else:
    BASE = Path(__file__).resolve().parent

DATA_ROOT = Path(os.environ.get("AILIB_DATA") or (BASE / "data"))
DATA_ROOT.mkdir(parents=True, exist_ok=True)
