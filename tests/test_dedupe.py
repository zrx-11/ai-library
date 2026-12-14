"""dedupe 的回归测试：按内容哈希认重复，别把同大小的不同书当同一本。

真实库里出过的事：同一份 PDF 连传 5 次，items 表 5 条同名记录、
data/books 下 5 份 4 MB 副本；翻原书时按书名挑文件，挑中哪份看运气。
"""
import os
import time

import db
import dedupe


def _setup(tmp_path, monkeypatch):
    """把 dedupe 的数据根、封面目录、哈希缓存、数据库都挪到 tmp。"""
    monkeypatch.setattr(dedupe, "DATA", tmp_path)
    monkeypatch.setattr(dedupe, "COVERS", tmp_path / "covers")
    monkeypatch.setattr(dedupe, "CACHE", tmp_path / "hashes.json")
    (tmp_path / "covers").mkdir(exist_ok=True)
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    db.init_db()


def _make(tmp_path, name, payload):
    p = tmp_path / name
    p.write_bytes(payload)
    return str(p)


def test_same_content_grouped(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    a = _make(tmp_path, "a.pdf", b"%PDF-1.4 same bytes")
    b = _make(tmp_path, "b.pdf", b"%PDF-1.4 same bytes")
    db.add_item("book", "同一本", "pdf", a)
    db.add_item("book", "同一本", "pdf", b)

    res = dedupe.scan()
    assert res["n_groups"] == 1
    assert res["n_dupe_items"] == 1
    assert res["reclaim"] == len(b"%PDF-1.4 same bytes")


def test_same_size_diff_content_not_grouped(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    a = _make(tmp_path, "a.pdf", b"AAAA")
    b = _make(tmp_path, "b.pdf", b"BBBB")
    db.add_item("book", "甲", "pdf", a)
    db.add_item("book", "乙", "pdf", b)

    res = dedupe.scan()
    assert res["n_groups"] == 0
    assert res["reclaim"] == 0


def test_cache_skips_rehash(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    a = _make(tmp_path, "a.pdf", b"cache me")
    b = _make(tmp_path, "b.pdf", b"cache me")
    db.add_item("book", "缓存", "pdf", a)
    db.add_item("book", "缓存", "pdf", b)
    dedupe.scan()  # 第一次：全算，写缓存

    calls = {"n": 0}
    real = dedupe.sha256_file

    def counting(p):
        calls["n"] += 1
        return real(p)

    monkeypatch.setattr(dedupe, "sha256_file", counting)
    res = dedupe.scan()
    assert res["n_groups"] == 1
    assert calls["n"] == 0          # 全走缓存，没有再读文件
    assert res["cache_hit"] == 2


def test_cache_invalidated_by_mtime(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    a = _make(tmp_path, "a.pdf", b"v1")
    b = _make(tmp_path, "b.pdf", b"v1")
    db.add_item("book", "改了", "pdf", a)
    db.add_item("book", "改了", "pdf", b)
    dedupe.scan()

    # 内容换成等长的另一串，并把 mtime 往前拨 —— 缓存必须失效
    with open(b, "wb") as f:
        f.write(b"v2")
    os.utime(b, (time.time() - 10, time.time() - 10))

    res = dedupe.scan()
    assert res["n_groups"] == 0


def test_dry_run_keeps_everything(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    a = _make(tmp_path, "a.pdf", b"same")
    b = _make(tmp_path, "b.pdf", b"same")
    ia = db.add_item("book", "试运行", "pdf", a)
    ib = db.add_item("book", "试运行", "pdf", b)

    res = dedupe.apply(dry_run=True)
    assert res["merged"] == 1
    assert res["reclaim"] == 4
    assert os.path.exists(a) and os.path.exists(b)
    assert db.get_item(ia) and db.get_item(ib)


def test_apply_merges_content_and_category(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    a = _make(tmp_path, "a.pdf", b"same payload")
    b = _make(tmp_path, "b.pdf", b"same payload")
    keep_id = db.add_item("book", "合并", "pdf", a, tags="")
    drop_id = db.add_item("book", "合并", "pdf", b, content="# 正文", tags="数学")
    c = db.conn()
    c.execute("INSERT INTO categories(name) VALUES('合集')")
    cat_id = c.execute("SELECT id FROM categories").fetchone()["id"]
    c.execute("INSERT INTO category_items(item_id,category_id) VALUES(?,?)", (drop_id, cat_id))
    c.commit()
    c.close()

    res = dedupe.apply(dry_run=False)
    assert res["merged"] == 1
    kept = res["detail"][0]["keep"]
    gone = res["detail"][0]["dropped"]
    # 保留哪条由 _pick_keep 决定：有正文/标签的那条优先，所以这里不预设 id
    assert gone == keep_id or gone == drop_id
    assert db.get_item(gone) is None
    assert not os.path.exists(b if gone == drop_id else a)
    merged = db.get_item(kept)
    assert merged["content"] == "# 正文"      # 正文没有随被删条目一起消失
    assert merged["tags"] == "数学"
    cc = db.conn()
    hit = cc.execute("SELECT 1 FROM category_items WHERE item_id=? AND category_id=?",
                     (kept, cat_id)).fetchone()
    cc.close()
    assert hit is not None                    # 分类归属转给了保留条目
    # 再扫一遍应当干净
    assert dedupe.scan()["n_groups"] == 0


def test_mounted_item_never_touched(tmp_path, monkeypatch):
    """挂载条目指向用户原始文件，即使内容撞车也不能删。"""
    _setup(tmp_path, monkeypatch)
    outside = tmp_path.parent / "outside.pdf"
    outside.write_bytes(b"mounted bytes")
    a = _make(tmp_path, "a.pdf", b"mounted bytes")
    db.add_item("book", "挂载", "pdf", str(outside), source="mount", abs_path=str(outside))
    db.add_item("book", "上传", "pdf", a)

    res = dedupe.scan()
    assert res["n_groups"] == 0
    assert os.path.exists(outside)