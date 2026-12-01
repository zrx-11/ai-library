"""BM25 在旧集（v2）与新集（v3）上的对照，用于检验预注册假设 H1。

同一套倒排、同一套打分、同一套指标口径，只换 query：
    v2: 130 条（词面型，含泄漏）
    v3: 90 条（真实感，口语/同义/跨语言各 30）

产物 data/eval_v3_bm25.json，含逐条明细，便于找失败案例。
"""

import io
import json
import math
import pickle
import time
from array import array
from collections import defaultdict

from rag.bm25_eval import K1, B, TOKS, DATA, tok_ids, score_one


def build_index(t0):
    docs = pickle.load(open(TOKS, "rb"))
    print("[load] tokens %d" % len(docs), flush=True)
    n = len(docs)
    dl = array("I")
    post = defaultdict(lambda: [array("I"), array("H")])
    for did, ids in enumerate(docs):
        dl.append(len(ids))
        cnt = {}
        for t in ids:
            cnt[t] = cnt.get(t, 0) + 1
        for t, c in cnt.items():
            post[t][0].append(did)
            post[t][1].append(c if c < 65535 else 65535)
    avgdl = sum(dl) / max(n, 1)
    idf = {t: math.log(1 + (n - len(p[0]) + 0.5) / (len(p[0]) + 0.5)) for t, p in post.items()}
    print("[bm25] docs=%d terms=%d avgdl=%.1f %.0fs" % (n, len(post), avgdl, time.time() - t0), flush=True)
    return post, idf, dl, avgdl


def search(q, post, idf, dl, avgdl, k=10):
    sc = defaultdict(float)
    for t in tok_ids(q["q"]):
        p = post.get(t)
        if not p:
            continue
        i_t = idf[t]
        post_t, tf_t = p
        for j in range(len(post_t)):
            d = post_t[j]
            tf = tf_t[j]
            sc[d] += i_t * tf * (K1 + 1) / (tf + K1 * (1 - B + B * dl[d] / avgdl))
    return [d for d, _ in sorted(sc.items(), key=lambda x: -x[1])[:k]]


def run(queries, post, idf, dl, avgdl, meta):
    detail = []
    for q in queries:
        docs = search(q, post, idf, dl, avgdl)
        r, m, nd = score_one(q, docs, meta, 10)
        detail.append({"q": q["q"], "type": q["type"], "subtype": q.get("subtype", "-"),
                       "R": r, "MRR": m, "nDCG": nd})
    return detail


def agg(rows, key):
    out = {}
    for g in sorted({r[key] for r in rows}):
        sub = [r for r in rows if r[key] == g]
        out[g] = [round(sum(x["R"] for x in sub) / len(sub), 4),
                  round(sum(x["MRR"] for x in sub) / len(sub), 4),
                  round(sum(x["nDCG"] for x in sub) / len(sub), 4), len(sub)]
    out["avg"] = round(sum(r["R"] for r in rows) / len(rows), 4)
    return out


def main():
    t0 = time.time()
    post, idf, dl, avgdl = build_index(t0)

    meta = [json.loads(l) for l in io.open(DATA / "index_v2" / "meta.jsonl", encoding="utf-8")]
    v2 = [json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v2.jsonl", encoding="utf-8")]
    v3 = [json.loads(l) for l in io.open(DATA / "corpus" / "eval_queries_v3.jsonl", encoding="utf-8")]

    d2 = run(v2, post, idf, dl, avgdl, meta)
    d3 = run(v3, post, idf, dl, avgdl, meta)

    out = {
        "v2": {"by_type": agg(d2, "type"), "n": len(d2)},
        "v3": {"by_type": agg(d3, "type"), "by_subtype": agg(d3, "subtype"), "n": len(d3)},
        "v3_detail": d3,
        "v2_detail": d2,
    }
    io.open(DATA / "eval_v3_bm25.json", "w", encoding="utf-8").write(
        json.dumps(out, ensure_ascii=False, indent=2))

    print("\n[V2 旧集] type   R@10   MRR   nDCG   n")
    for k, v in out["v2"]["by_type"].items():
        if k == "avg":
            print("            avg   %.3f        (n=%d)" % (v, out["v2"]["n"]))
        else:
            print("            %-11s %.3f %.3f %.3f %d" % (k, v[0], v[1], v[2], v[3]))

    print("\n[V3 新集] type   R@10   MRR   nDCG   n")
    for k, v in out["v3"]["by_type"].items():
        if k == "avg":
            print("            avg   %.3f        (n=%d)" % (v, out["v3"]["n"]))
        else:
            print("            %-11s %.3f %.3f %.3f %d" % (k, v[0], v[1], v[2], v[3]))
    print("\n[V3 新集] subtype R@10  MRR   nDCG")
    for k, v in out["v3"]["by_subtype"].items():
        if k != "avg":
            print("            %-11s %.3f %.3f %.3f %d" % (k, v[0], v[1], v[2], v[3]))
    print("\n[done] %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
