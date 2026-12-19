"""dedupe.py — 同内容文件去重

上传口每收一次文件就新建一个 UUID 文件、插一条 items 记录。同一本书
传两遍，磁盘上就是两份字节、库里两条同名记录，翻原书时"按书名找文件"
会在这两条里挑一条，挑错就是静默错页。

这里按 SHA-256 认内容，做两件事：
1. `scan()` 给出「哪些条目的字节完全一样、留哪条、删哪些、能省多少字节」；
2. `apply()` 真正执行：合并 content/tags/分类归属/封面，删条目，删磁盘副本。

只动 data/ 目录里的副本；挂载条目（source=mount）指向的是用户原始文件，
一律不哈希、不删除。
"""
import hashlib
import json
import os
import time
from collections import defaultdict
from pathlib import Path

import db
import paths

DATA = paths.DATA_ROOT
COVERS = DATA / "covers"
CACHE = DATA / "hashes.json"
CHUNK = 1 << 20
COVER_EXTS = (".png", ".jpg", ".jpeg")


# ---------- 内容哈希 ----------
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(CHUNK), b""):
            h.update(blk)
    return h.hexdigest()


def _load_cache():
    try:
        with open(CACHE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and d.get("version") == 1 else {"version": 1, "files": {}}
    except (OSError, ValueError):
        return {"version": 1, "files": {}}


def _save_cache(cache):
    try:
        tmp = CACHE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
        os.replace(tmp, CACHE)
    except OSError:
        pass


def digest(path, cache=None):
    """文件内容 SHA-256；size+mtime 没变就复用上次结果。"""
    st = os.stat(path)
    key = os.path.abspath(path)
    if cache is not None:
        hit = cache["files"].get(key)
        if hit and hit.get("size") == st.st_size and hit.get("mtime_ns") == st.st_mtime_ns:
            return hit["sha"]
    sha = sha256_file(path)
    if cache is not None:
        cache["files"][key] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha": sha}
    return sha


# ---------- 候选筛选 ----------
def _under_data(p):
    try:
        Path(p).resolve().relative_to(DATA.resolve())
        return True
    except (ValueError, OSError):
        return False


def _candidates(items=None, skipped=None):
    rows = items if items is not None else db.list_items()
    out = []
    for r in rows:
        p = r.get("path") or ""
        if not p:
            continue
        if p.startswith(("http://", "https://")):
            if skipped is not None:
                skipped["url"] += 1
            continue
        if r.get("source") == "mount":
            if skipped is not None:
                skipped["mounted"] += 1
            continue
        if not os.path.isfile(p):
            if skipped is not None:
                skipped["missing"] += 1
            continue
        if not _under_data(p):
            if skipped is not None:
                skipped["outside"] += 1
            continue
        out.append(r)
    return out


def _cover_of(iid):
    for ext in COVER_EXTS:
        p = COVERS / f"{iid}{ext}"
        if p.exists():
            return p
    return None


def _pick_keep(group):
    """保留哪条：先看有没有封面，再比正文/标签是否为空，最后取 id 小的。

    id 小的是最早入库的那条，索引与外部引用最可能指向它。
    """
    def score(r):
        return (1 if _cover_of(r["id"]) else 0,
                1 if (r.get("content") or "").strip() else 0,
                1 if (r.get("tags") or "").strip() else 0,
                -int(r["id"]))
    return max(group, key=score)


def scan(items=None, use_cache=True):
    """按内容哈希分组。返回分组明细与总计，不做任何修改。"""
    skipped = {"mounted": 0, "missing": 0, "outside": 0, "url": 0}
    cand = _candidates(items, skipped)
    bysize = defaultdict(list)
    for r in cand:
        try:
            n = os.path.getsize(r["path"])
        except OSError:
            skipped["missing"] += 1
            continue
        bysize[(r.get("type"), n)].append(r)

    cache = _load_cache() if use_cache else None
    groups = []
    hashed = 0
    cache_hit = 0
    for (_, size), rs in bysize.items():
        if size <= 0 or len(rs) < 2:
            continue
        bysha = defaultdict(list)
        for r in rs:
            key = os.path.abspath(r["path"])
            before = cache["files"].get(key) if cache is not None else None
            sha = digest(r["path"], cache)
            if before is not None and before.get("sha") == sha:
                cache_hit += 1
            else:
                hashed += 1
            bysha[sha].append(r)
        for sha, g in bysha.items():
            if len(g) < 2:
                continue
            keep = _pick_keep(g)
            drop = [x for x in g if x["id"] != keep["id"]]
            groups.append({
                "sha": sha,
                "size": size,
                "title": keep.get("title") or "",
                "keep": int(keep["id"]),
                "drop": [int(x["id"]) for x in drop],
                "ids": [int(x["id"]) for x in g],
                "reclaim": size * (len({Path(x["path"]).resolve() for x in g}) - 1),
            })
    if cache is not None:
        _save_cache(cache)

    groups.sort(key=lambda g: -g["reclaim"])
    return {
        "ok": True,
        "groups": groups,
        "n_groups": len(groups),
        "n_dupe_items": sum(len(g["drop"]) for g in groups),
        "reclaim": sum(g["reclaim"] for g in groups),
        "scanned": len(cand),
        "hashed": hashed,
        "cache_hit": cache_hit,
        "skipped": skipped,
    }


def find_existing(sha, size, items=None):
    """库里有没有内容完全相同的条目。返回 items 记录（dict）或 None。

    先按文件大小过滤，再逐个算哈希；13 条本地文件约 10 ms，且有缓存。
    """
    for r in _candidates(items):
        p = r["path"]
        try:
            if size and os.path.getsize(p) != size:
                continue
        except OSError:
            continue
        if digest(p) == sha:
            return r
    return None


# ---------- 执行合并 ----------
def apply(result=None, dry_run=False, items=None, log=None):
    """按 scan 的结果合并重复条目。

    每条被删的条目：分类归属转给保留条目 → 正文/标签/封面缺失项补齐 →
    删记录 → 删磁盘副本（仅 data/ 内）。dry_run=True 时只算不删。
    """
    if result is None:
        result = scan(items=items)
    done = []
    skipped = []
    for g in result.get("groups", []):
        keep_id = g["keep"]
        keep = db.get_item(keep_id)
        if not keep:
            continue
        retained = {Path(keep["path"]).resolve()}
        if not dry_run:
            # 删除前绕过扫描缓存，防止内容在预览后变化或保留文件已丢失。
            if not _candidates([keep]) or sha256_file(keep["path"]) != g["sha"]:
                skipped.extend(g["drop"])
                continue
        for did in g["drop"]:
            row = db.get_item(did)
            if not row or did == keep_id:
                continue
            path = Path(row["path"]).resolve()
            saved = 0 if path in retained else g["size"]
            if dry_run:
                retained.add(path)
            else:
                if (row["type"] != keep["type"] or not _candidates([row])
                        or sha256_file(row["path"]) != g["sha"]):
                    skipped.append(did)
                    continue
                _merge_into(keep, row)
                _reassign_categories(did, keep_id)
                db.delete_item(did)
                if saved:
                    # 还有条目指向同一文件时保留它，包括其他类别和挂载条目。
                    if any(Path(r["path"]).resolve() == path for r in db.list_items()
                           if r.get("path") and not r["path"].startswith(("http://", "https://"))):
                        saved = 0
                    else:
                        try:
                            os.remove(row["path"])
                        except OSError:
                            saved = 0
                keep = db.get_item(keep_id) or keep
            done.append({"keep": keep_id, "dropped": did, "title": row.get("title") or "",
                         "bytes": saved})
            if log:
                log(f"  合并 #{did} → #{keep_id}  {row.get('title') or ''}  省 {saved} B")
    return {
        "ok": True,
        "dry_run": dry_run,
        "merged": len(done),
        "reclaim": sum(d["bytes"] for d in done),
        "detail": done,
        "skipped_ids": skipped,
    }


def _merge_into(keep, row):
    """把被删条目的正文、标签挪到保留条目上，避免合并丢内容。"""
    patch = {}
    if not (keep.get("content") or "").strip() and (row.get("content") or "").strip():
        patch["content"] = row["content"]
    if not (keep.get("tags") or "").strip() and (row.get("tags") or "").strip():
        patch["tags"] = row["tags"]
    if patch:
        db.update_item(keep["id"], **patch)
        keep.update(patch)
    src = _cover_of(row["id"])
    if src and not _cover_of(keep["id"]):
        try:
            src.replace(COVERS / f"{keep['id']}{src.suffix}")
        except OSError:
            pass


def _reassign_categories(drop_id, keep_id):
    c = db.conn()
    try:
        rows = c.execute("SELECT category_id FROM category_items WHERE item_id=?",
                         (drop_id,)).fetchall()
        for r in rows:
            c.execute("INSERT OR IGNORE INTO category_items(item_id,category_id) VALUES(?,?)",
                      (keep_id, r["category_id"]))
        c.execute("DELETE FROM category_items WHERE item_id=?", (drop_id,))
        c.commit()
    finally:
        c.close()


def stats():
    """给自检用的一行摘要。"""
    r = scan()
    return {"n_groups": r["n_groups"], "n_dupe_items": r["n_dupe_items"],
            "reclaim": r["reclaim"], "scanned": r["scanned"]}


if __name__ == "__main__":
    t0 = time.time()
    res = scan()
    print(json.dumps({k: v for k, v in res.items() if k != "groups"}, ensure_ascii=False, indent=2))
    for g in res["groups"]:
        print(f"  x{len(g['ids'])}  {g['title'][:30]:32s} keep #{g['keep']} drop {g['drop']} "
              f"{g['reclaim']} B")
    print(f"scan {time.time() - t0:.2f}s")