"""增量入库的回归测试：五处产物追加是否对齐、能否检索到、能不能回滚。

用一个 6 块、8 维的假索引，不碰真索引、不载模型，跑完约 1 秒。跑法：
    .\\venv\\Scripts\\python.exe -m pytest tests -q
"""
import json
import math
import pickle
from array import array

import numpy as np
import pytest

faiss = pytest.importorskip("faiss")

from rag import incremental as inc


DIM = 8
BASE_TEXTS = [
    "儒家讲仁者爱人，克己复礼为仁。",
    "道家讲道法自然，无为而无不为。",
    "墨家讲兼爱非攻，尚同尚贤。",
    "法家讲以法治国，信赏必罚。",
    "兵家讲知己知彼，百战不殆。",
    "名家讲白马非马，合同异离坚白。",
]
NEW_ROWS = [
    {"book": "新书", "chapter": "第一則", "type": "book", "cat": "古典小说",
     "text": "[书] 新书\n[第一則]\n豆棚底下乘凉，说一段介之推火封妒妇的故事。"},
    {"book": "新书", "chapter": "第二則", "type": "book", "cat": "古典小说",
     "text": "[书] 新书\n[第二則]\n范少伯泛舟五湖，水葬西施的旧闻。"},
]


def _unit(n, seed=0):
    rng = np.random.default_rng(seed)
    v = rng.normal(size=(n, DIM)).astype(np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def _bm25_cache(texts):
    from rag.bm25_index import tok_ids
    dl = array("I")
    post = {}
    for did, t in enumerate(texts):
        ids = tok_ids(t)
        dl.append(len(ids))
        cnt = {}
        for x in ids:
            cnt[x] = cnt.get(x, 0) + 1
        for x, c in cnt.items():
            pl = post.setdefault(x, [array("I"), array("H")])
            pl[0].append(did)
            pl[1].append(c)
    n = len(dl)
    avgdl = sum(dl) / n
    idf = {t: math.log(1 + (n - len(p[0]) + 0.5) / (len(p[0]) + 0.5))
           for t, p in post.items()}
    return {"post": post, "idf": idf, "dl": dl, "avgdl": avgdl,
            "tokens": [tok_ids(t) for t in texts]}


@pytest.fixture
def fake_index(tmp_path):
    idx = tmp_path / "index_v2"
    corpus = tmp_path / "corpus"
    idx.mkdir()
    corpus.mkdir()
    vecs = _unit(len(BASE_TEXTS), seed=1)
    np.save(idx / "dense.npy", vecs)
    index = faiss.IndexFlatIP(DIM)
    index.add(vecs)
    faiss.write_index(index, str(idx / "dense.faiss"))
    with open(idx / "lexical.pkl", "wb") as f:
        pickle.dump([{"1": 0.5, "2": 0.3} for _ in BASE_TEXTS], f, protocol=4)
    with open(idx / "meta.jsonl", "w", encoding="utf-8") as f:
        for i, t in enumerate(BASE_TEXTS):
            f.write(json.dumps({"id": i, "book": "旧书%d" % i, "type": "book",
                                "chapter": "", "text": t}, ensure_ascii=False) + "\n")
    with open(corpus / "chunk_texts.pkl", "wb") as f:
        pickle.dump(list(BASE_TEXTS), f, protocol=4)
    cache = _bm25_cache(BASE_TEXTS)
    with open(corpus / "bm25_tokens.pkl", "wb") as f:
        pickle.dump(cache.pop("tokens"), f, protocol=4)
    with open(idx / "bm25_post.pkl", "wb") as f:
        pickle.dump(cache, f, protocol=4)
    return idx, corpus


def test_append_keeps_five_artifacts_aligned(fake_index):
    idx, corpus = fake_index
    vecs = _unit(len(NEW_ROWS), seed=2)
    lex = [{"7": 0.9} for _ in NEW_ROWS]
    inc.apply_append(NEW_ROWS, vecs, lex, None, index_dir=idx, corpus_dir=corpus)

    st = inc.read_status(idx, corpus)
    assert st["consistent"], st
    assert st["meta"] == len(BASE_TEXTS) + len(NEW_ROWS)
    assert st["faiss"] == st["meta"] and st["dense"] == st["meta"]
    assert st["lexical"] == st["meta"] and st["texts"] == st["meta"]
    assert st["bm25"] == st["meta"]
    assert st["batches"][-1]["chunks"] == len(NEW_ROWS)


def test_online_hybrid_matches_without_loading_redundant_files(fake_index):
    from rag.search import Searcher
    idx, _ = fake_index
    full = Searcher(index_dir=idx, load_bm25=True)
    vec = _unit(1, seed=17)[0]
    def retrieve(engine):
        return engine.search(vec.copy(), {}, k=5, qtext=BASE_TEXTS[1], mode="hybrid")
    expected = retrieve(full)
    # 同一个小索引，故意拿走非必需文件以确保没有额外读入。
    (idx / "dense.npy").rename(idx / "held-matrix.npy")
    (idx / "lexical.pkl").rename(idx / "held-sparse.pkl")
    online = Searcher(index_dir=idx, load_bm25=True, keep_dense=False, load_sparse=False)
    assert online.dense is online.lex is online.postings is None
    assert expected and retrieve(online) == expected


def test_new_chunk_is_retrievable_by_dense_and_bm25(fake_index):
    idx, corpus = fake_index
    vecs = _unit(len(NEW_ROWS), seed=2)
    inc.apply_append(NEW_ROWS, vecs, [{"7": 0.9} for _ in NEW_ROWS], None,
                     index_dir=idx, corpus_dir=corpus)

    index = faiss.read_index(str(idx / "dense.faiss"))
    q = vecs[0:1] / np.linalg.norm(vecs[0:1], axis=1, keepdims=True)
    _, ids = index.search(q.astype(np.float32), 1)
    assert int(ids[0][0]) == len(BASE_TEXTS)  # 新块排在第一位

    from rag.bm25_index import BM25
    b = BM25(index_dir=idx, verbose=False)
    hit = b.search("豆棚 介之推", k=3)
    assert len(BASE_TEXTS) in hit


def test_rollback_restores_baseline(fake_index):
    idx, corpus = fake_index
    vecs = _unit(len(NEW_ROWS), seed=3)
    inc.apply_append(NEW_ROWS, vecs, [{"7": 0.9} for _ in NEW_ROWS], None,
                     index_dir=idx, corpus_dir=corpus)
    keep = inc.rollback(idx, corpus)
    assert keep == len(BASE_TEXTS)

    st = inc.read_status(idx, corpus)
    assert st["consistent"] and st["meta"] == len(BASE_TEXTS)
    assert st["batches"] == []
    index = faiss.read_index(str(idx / "dense.faiss"))
    assert index.ntotal == len(BASE_TEXTS)


def test_text_to_rows_keeps_chapter_and_size_bound():
    text = "第一則　試筆\n" + "天行健，君子以自強不息。" * 120 + "\n第二則　再試\n" + "地勢坤。" * 40
    rows = inc.text_to_rows(text, "測試書", "古典小说")
    assert len(rows) >= 2
    assert rows[0]["chapter"].startswith("第一則")
    assert max(len(r["text"]) for r in rows) <= inc.HARD + 40
    assert all(r["text"].startswith("[书] 測試書") for r in rows)

def test_searcher_applies_batch_in_place(fake_index):
    """服务里的 Searcher 不重建，直接把新块并进内存：faiss、meta、lex、BM25 都要跟着走。"""
    from rag.search import Searcher

    idx, corpus = fake_index
    s = Searcher(load_sparse=True, index_dir=str(idx), load_bm25=True)
    assert s.index.ntotal == len(BASE_TEXTS)

    vecs = _unit(len(NEW_ROWS), seed=3)
    inc.apply_append(NEW_ROWS, vecs, [{"7": 0.9} for _ in NEW_ROWS], None,
                     index_dir=idx, corpus_dir=corpus)
    out = s.apply_incremental(prev_n=len(BASE_TEXTS))

    assert out == {"added": 2, "ntotal": 8}
    assert len(s.meta) == 8 and s.books["新书"] == [6, 7]
    assert len(s.lex) == 8 and len(s.postings["1"]) == 6 and len(s.postings["7"]) == 2
    top = list(s.dense_search(vecs[0], k=3))
    assert top and top[0] == 6, top


def test_text_to_rows_maps_page_markers():
    """上传 PDF 的 [[PAGE n]] 不能进正文，但要落到 page_start / page_end。"""
    text = "[[PAGE 1]]\n" + "第一页的正文。" * 20 + "\n[[PAGE 2]]\n" + "第二页的正文。" * 20
    rows = inc.text_to_rows(text, "分页书", "测试")
    assert len(rows) == 1, rows
    assert rows[0]["page_start"] == 1 and rows[0]["page_end"] == 2
    assert "[[PAGE" not in rows[0]["text"]


def test_text_to_rows_does_not_collapse_pages_to_whole_book():
    text = "".join("[[PAGE %d]]\n" % p + ("第%d页正文。" % p) * 120 + "\n" for p in (1, 2, 3))
    rows = inc.text_to_rows(text, "三页书", "测试")
    assert len(rows) >= 2, rows
    assert rows[0]["page_start"] == 1
    assert rows[-1]["page_end"] == 3
    # 第一块不该直接覆盖到最后一页——那是“一章只 flush 一次”的旧 bug
    assert rows[0]["page_end"] < 3
    pages = [(r["page_start"], r["page_end"]) for r in rows]
    assert pages == sorted(pages)
