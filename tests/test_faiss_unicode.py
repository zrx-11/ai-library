"""FAISS 索引读写对中文路径的回归测试。"""
import numpy as np


def test_faiss_io_roundtrip_in_unicode_directory(tmp_path):
    import faiss

    from rag import faiss_io

    folder = tmp_path / "中文目录" / "index_v2"
    folder.mkdir(parents=True)
    path = folder / "dense.faiss"
    idx = faiss.IndexFlatIP(4)
    idx.add(np.eye(4, dtype=np.float32))
    faiss_io.write_index(idx, path)
    assert path.is_file() and path.stat().st_size > 0

    loaded = faiss_io.read_index(path)
    assert loaded.d == 4
    assert loaded.ntotal == 4
    scores, ids = loaded.search(np.array([[1, 0, 0, 0]], dtype=np.float32), 1)
    assert int(ids[0][0]) == 0
    assert abs(float(scores[0][0]) - 1.0) < 1e-5


def test_unicode_stream_never_allocates_full_serialized_copy(tmp_path, monkeypatch):
    import faiss
    from rag import faiss_io
    import pytest
    if not hasattr(faiss, "PyCallbackIOReader") or not hasattr(faiss, "PyCallbackIOWriter"):
        pytest.skip("此版本没有流式 I/O 回调")
    def unexpected(*args):
        raise AssertionError("流式读写不应请求整份序列化结果")
    monkeypatch.setattr(faiss, "serialize_index", unexpected)
    monkeypatch.setattr(faiss, "deserialize_index", unexpected)
    monkeypatch.setattr(faiss_io, "BLOCK", 128)
    idx = faiss.IndexFlatIP(16)
    vectors = np.random.default_rng(42).standard_normal((213, 16)).astype("float32")
    idx.add(vectors)
    path = tmp_path / "中文路径 含空格.faiss"
    faiss_io.write_index(idx, path)
    loaded = faiss_io.read_index(path)
    assert loaded.ntotal == 213
    np.testing.assert_allclose(loaded.reconstruct_n(0, 213), vectors)


def test_index_directories_follow_data_variable(tmp_path):
    import subprocess, sys, os
    code = """
from pathlib import Path
import os
from rag import config, extract, incremental, hotindex
root = Path(os.environ["AILIB_DATA"])
assert config.INDEX_V2 == incremental.IDX == hotindex.IDX == root / "index_v2"
assert incremental.CORPUS == root / "corpus"
assert extract.OUT_DIR.is_relative_to(root)
"""
    subprocess.run([sys.executable, "-B", "-c", code], check=True,
                   env=dict(os.environ, AILIB_DATA=str(tmp_path / "临时资料")))
