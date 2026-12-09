"""结果层策略的回归测试：每书配额、同书降权、版本组折叠。

这三个函数都只吃 meta / ids，不碰 Faiss 与模型，所以测试可以在几毫秒内跑完，
不需要 1.4 GB 索引，也不占显存。跑法：
    .\\venv\\Scripts\\python.exe -m pytest tests -q
"""
from rag.search import Searcher


def make_meta(books):
    return [{"book": b, "title": f"{b}-{i}"} for i, b in enumerate(books)]


def bare_searcher(meta):
    """绕过 __init__，只注入策略函数需要的字段。"""
    s = object.__new__(Searcher)
    s.meta = meta
    s.version_of = {}
    s.last_fold = {}
    return s


def test_limit_per_book_zero_is_passthrough():
    ids = [0, 1, 2, 3]
    meta = make_meta(["A", "A", "A", "B"])
    assert Searcher.limit_per_book(ids, meta, 0) == ids
    assert Searcher.limit_per_book(ids, meta, None) == ids


def test_limit_per_book_keeps_first_two_per_book():
    # 模拟重排后的顺序：A 连占 4 条，B、C 各 1 条
    ids = [0, 1, 2, 3, 4, 5]
    meta = make_meta(["A", "A", "A", "A", "B", "C"])
    out = Searcher.limit_per_book(ids, meta, 2)
    assert out == [0, 1, 4, 5]


def test_limit_per_book_does_not_reorder():
    ids = [5, 0, 4, 1, 3, 2]
    meta = make_meta(["C", "A", "B", "A", "A", "A"])
    out = Searcher.limit_per_book(ids, meta, 2)
    assert out == [5, 0, 4, 2]


def test_book_boost_demotes_extra_chunks():
    meta = make_meta(["A", "A", "A", "B"])
    s = bare_searcher(meta)
    scores = {0: 0.9, 1: 0.8, 2: 0.7, 3: 0.6}
    out = s.book_boost(scores, per_book=2, decay=0.35)
    assert out[0] == 0.9 and out[1] == 0.8
    assert abs(out[2] - 0.7 * 0.35) < 1e-9
    assert out[3] == 0.6


def test_collapse_versions_keeps_best_and_counts_rest():
    meta = make_meta(["A-v1", "A-v2", "A-v3", "B"])
    s = bare_searcher(meta)
    s.version_of = {"A-v1": "gA", "A-v2": "gA", "A-v3": "gA"}
    out = s._finish({0: 0.9, 1: 0.8, 2: 0.7, 3: 0.6}, k=10, collapse=True)
    assert list(out) == [0, 3]
    assert s.last_fold == {0: 2}


def test_collapse_off_keeps_all():
    meta = make_meta(["A-v1", "A-v2", "A-v3", "B"])
    s = bare_searcher(meta)
    s.version_of = {"A-v1": "gA", "A-v2": "gA", "A-v3": "gA"}
    out = s._finish({0: 0.9, 1: 0.8, 2: 0.7, 3: 0.6}, k=10, collapse=False)
    assert list(out) == [0, 1, 2, 3]
    assert s.last_fold == {}
