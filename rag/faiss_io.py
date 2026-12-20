"""FAISS 索引读写：兼容 Windows 下含中文等非 ASCII 字符的目录。

faiss 的 C++ IOReader 直接用窄字符 fopen，Windows 上遇到中文路径会报
"could not open ... for reading"。非 ASCII 路径优先由 Python 分块传输，
仅在旧版绑定缺少回调时回退到序列化接口，避免为大索引构造整份字节缓冲区。
"""
from pathlib import Path

import faiss
import numpy as np

BLOCK = 1024 * 1024


def _is_ascii(path) -> bool:
    try:
        str(path).encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def read_index(path):
    p = Path(path)
    if _is_ascii(p):
        return faiss.read_index(str(p))
    if hasattr(faiss, "PyCallbackIOReader"):
        with p.open("rb") as stream:
            reader = faiss.PyCallbackIOReader(stream.read, BLOCK)
            return faiss.read_index(reader)
    if hasattr(faiss, "deserialize_index"):
        data = np.memmap(p, dtype=np.uint8, mode="r")
        try:
            return faiss.deserialize_index(np.asarray(data))
        finally:
            del data
    # 极老版本 faiss 没有 deserialize_index：复制到 ASCII 临时路径再读。
    import os
    import shutil
    import tempfile

    fd, tmp = tempfile.mkstemp(prefix="ailib-faiss-", suffix=".faiss")
    os.close(fd)
    try:
        shutil.copyfile(p, tmp)
        return faiss.read_index(tmp)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def write_index(index, path):
    p = Path(path)
    if _is_ascii(p):
        faiss.write_index(index, str(p))
        return
    if hasattr(faiss, "PyCallbackIOWriter"):
        with p.open("wb") as stream:
            writer = faiss.PyCallbackIOWriter(stream.write, BLOCK)
            faiss.write_index(index, writer)
        return
    if hasattr(faiss, "serialize_index"):
        data = faiss.serialize_index(index)
        with open(p, "wb") as f:
            data.tofile(f)
        return
    import os
    import shutil
    import tempfile

    fd, tmp = tempfile.mkstemp(prefix="ailib-faiss-", suffix=".faiss")
    os.close(fd)
    try:
        faiss.write_index(index, tmp)
        shutil.copyfile(tmp, p)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
