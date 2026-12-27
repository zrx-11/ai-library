"""agent.py — 内嵌 Agent（可插拔，设置页填个人 API Key 启用）
自研轻量 RAG 链路（答辩出彩点，不依赖 LangChain/LlamaIndex/Dify）：
  L1 规则检索：关键词命中打分（标题>标签>正文）+ 题目加权，轻量可离线
  L2 向量检索：Chroma + BAAI/bge-small-zh-v1.5 本地 embedding，语义相似度 top-k
  检索结果融合注入上下文 → LLM 流式回答（兼容 DeepSeek / 通义 / 豆包 / Ollama）
"""
import re
import threading
from collections import Counter

from db import get_setting, conn
import lightweight

# ---------- L2 向量检索（懒加载，缺依赖自动降级 L1） ----------
# 轻量模式：禁止导入 fastembed，只允许已安装的 chromadb + 远程 embedding API；
# 没配远程 API 或没装 chromadb 时自动退回 L1 规则检索。
_VEC_OK = False
if lightweight.enabled():
    try:
        import chromadb  # noqa: F401
        _VEC_OK = lightweight.embedding_configured()
    except Exception:
        _VEC_OK = False
else:
    try:
        import chromadb
        from fastembed import TextEmbedding
        _VEC_OK = True
    except Exception:
        _VEC_OK = False

_embed_model = None
_collection = None
_lock = threading.Lock()
_VEC_DIR = None  # app 启动时注入：BASE / "data" / "vector"


def _vec_ready() -> bool:
    if not _VEC_OK:
        return False
    return True if not lightweight.enabled() else lightweight.embedding_configured()

STOPWORDS = set("的了吗呢吧啊哦嗯这那一是有和我你他她它在与及或了着过个就要都地得").union(
    set("请问帮我关于什么怎么为什么如何哪些介绍一下总结解释分析谈谈你觉得可以").union(set("\n\r\t ")))


def set_vec_dir(path):
    global _VEC_DIR
    _VEC_DIR = path


def _get_embed():
    global _embed_model
    if _embed_model is None:
        from fastembed import TextEmbedding
        _embed_model = TextEmbedding("BAAI/bge-small-zh-v1.5")
    return _embed_model


def _embed_texts(texts):
    """统一 embedding 入口：轻量走远程 API，本地仍用 fastembed。"""
    if lightweight.enabled():
        return lightweight.embed_texts(texts)
    return [v.astype("float32").tolist() for v in _get_embed().embed(texts)]


def _vec_unavailable_msg() -> str:
    if lightweight.enabled():
        if not lightweight.embedding_configured():
            return "轻量模式：未配置远程 embedding（AILIB_EMBEDDING_*），已用关键词检索兜底"
        return "轻量模式：未安装 chromadb，已用关键词检索兜底（pip install chromadb 可启用远程向量检索）"
    return "向量库未安装（pip install chromadb fastembed），已用规则检索兜底"


def _get_collection():
    global _collection
    if not _vec_ready() or not _VEC_DIR:
        return None
    if _collection is None:
        with _lock:
            if _collection is None:
                client = chromadb.PersistentClient(path=_VEC_DIR)
                _collection = client.get_or_create_collection(
                    "ailib", metadata={"hnsw:space": "cosine"})
    return _collection


def index_all(force=False):
    """把全部条目的标题+标签+正文摘要向量化入库（幂等：按 id 去重）"""
    if not _vec_ready():
        return 0, _vec_unavailable_msg()
    col = _get_collection()
    if col is None:
        return 0, "向量目录未初始化"
    c = conn()
    rows = c.execute(
        "SELECT id,title,substr(content,1,400) AS content,tags,fmt,type FROM items").fetchall()
    c.close()
    if not rows:
        return 0, "书库为空"
    # 已存在的 id
    if not force:
        try:
            old = col.get(include=["metadatas"])["ids"]
        except Exception:
            old = []
        old_set = set(old)
    else:
        old_set = set()
    docs, ids, metas = [], [], []
    for r in rows:
        iid = str(r["id"])
        if iid in old_set:
            continue
        title = r["title"] or ""
        tags = r["tags"] or ""
        body = (r["content"] or "").strip()
        snippet = body[:400].replace("\n", " ")
        doc = f"{title}\n{tags}\n{snippet}".strip()
        if not doc:
            doc = title or f"item-{r['id']}"
        docs.append(doc)
        ids.append(iid)
        metas.append({"id": iid, "title": title, "fmt": r["fmt"], "tags": tags, "type": r["type"]})
    if not docs:
        return len(old_set), f"无需新增（已有 {len(old_set)} 条向量）"
    embs = _embed_texts(docs)
    for i in range(0, len(ids), 64):
        col.upsert(ids=ids[i:i + 64], documents=docs[i:i + 64],
                   embeddings=embs[i:i + 64], metadatas=metas[i:i + 64])
    return len(ids), f"向量库已重建/增量：新增 {len(ids)} 条"


def _vector_retrieve(question, top_k=8):
    """L2：语义相似度 top-k → [dict(id,title,tags,score,snippet)]；失败返回 None"""
    if not _vec_ready():
        return None
    try:
        col = _get_collection()
        if col is None:
            return None
        q = _embed_texts([question])[0]
        res = col.query(query_embeddings=[q], n_results=min(top_k * 2, 50),
                        include=["documents", "metadatas", "distances"])
        out = []
        for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
            out.append({
                "id": meta.get("id", ""),
                "title": meta.get("title", "") or doc.split("\n")[0],
                "tags": meta.get("tags", ""),
                "type": meta.get("type", ""),
                "fmt": meta.get("fmt", ""),
                "score": round(max(0.0, 1.0 - dist), 3),   # cosine 距离→相似度
                "snippet": doc,
            })
        return out
    except Exception:
        return None


# ---------- L1 规则检索（离线兜底 + 融合补充） ----------
def _keywords(question):
    """轻量分词：去掉停用词后，取连续中文 2 字词 + 英文单词"""
    words = []
    for seg in re.split(r"[\s,，。；;、.!！?？:：'\"“”《》]+", question):
        seg = seg.strip()
        if not seg or seg in STOPWORDS:
            continue
        if re.fullmatch(r"[A-Za-z0-9._%-]+", seg):
            words.append(seg.lower())
        elif len(seg) >= 2:
            words.append(seg)
            for i in range(len(seg) - 1):
                words.append(seg[i:i + 2])  # 二元组提高中文命中率
    return [w for w in words if w not in STOPWORDS and len(w) >= 2]


def _excerpt(body, terms, size=300):
    """围绕最长的已命中词截取一段连续原文，避免结果只显示开头。"""
    lower = body.lower()
    pos = next((lower.find(term) for term in sorted(terms, key=len, reverse=True)
                if term in lower), 0)
    start = max(0, min(pos - 70, len(body) - size))
    return body[start:start + size].replace("\n", " ")


def _rule_retrieve(question, top_n=8):
    """L1：标题、标签及库内摘要前 2000 字。相同关键词只计一次。"""
    kws = list(dict.fromkeys(w.lower() for w in _keywords(question)))
    if not kws:
        fallback = re.findall(r"[\u4e00-\u9fa5A-Za-z0-9]{2,}", question.lower())
        kws = list(dict.fromkeys(fallback))[:8]
    c = conn()
    rows = c.execute("SELECT id,title,substr(content,1,2000) AS content,tags,fmt,type FROM items ORDER BY id DESC").fetchall()
    c.close()
    scored = []
    for r in rows:
        title = (r["title"] or "").lower()
        tags = (r["tags"] or "").lower()
        body = (r["content"] or "").lower()
        hit = Counter()
        for w in kws:
            if w in title:
                hit["title"] += 1
            if w in tags:
                hit["tags"] += 1
            if w in body:
                hit["body"] += 1
        if not hit:
            continue
        score = hit["title"] * 3 + hit["tags"] * 2 + hit["body"]
        if r["type"] == "problem":
            score += 1   # 题目 LaTeX 略加权，鼓励命中知识点
        scored.append((score, r))
    scored.sort(key=lambda x: -x[0])
    return [{"id": r["id"], "title": r["title"] or "", "tags": r["tags"] or "", "score": s,
             "type": r["type"], "fmt": r["fmt"], "snippet": _excerpt(r["content"] or "", kws)}
            for s, r in scored[:top_n]]


# ---------- 上下文组装（L2 ∪ L1 融合） ----------
def build_context(question, top_k=8):
    """返回 (context_text, retrieval_meta)：
    retrieval_meta 用于前端展示“命中了哪几本书/题目”（答辩可演示 RAG 链路）"""
    vec = _vector_retrieve(question, top_k) if _vec_ready() else None
    rule = _rule_retrieve(question, top_k)
    literal = {str(it["id"]): it for it in rule}
    merged, seen = [], set()
    for src in (vec, rule):   # 向量优先，规则补充
        if not src:
            continue
        for it in src:
            key = str(it["id"])
            if key in seen:
                continue
            seen.add(key)
            # Chroma 编号为字符串，SQLite 为整数。顺序和分数沿用语义召回，
            # 同条目优先展示现有目录中的题名与命中片段。
            merged.append({**literal[key], "score": it.get("score", 0)} if key in literal else it)
        if len(merged) >= top_k:
            break
    lines = []
    meta = []
    for it in merged[:top_k]:
        tag = it.get("tags") or ""
        kind = {"book": "书籍", "note": "笔记", "problem": "题目", "link": "收藏"}.get(
            it.get("type"), "题目" if it.get("fmt") == "problem" else "书架条目")
        if "微信读书" in tag:
            kind = "微信读书"
        lines.append(f"- [{kind}]《{it['title']}》标签:{tag} | 片段:{it['snippet'][:300]}")
        meta.append({"id": it["id"], "title": it["title"],
                     "tags": tag, "score": it.get("score", 0),
                     "kind": kind, "snippet": it["snippet"][:300]})
    if not merged:
        return "", []
    ctx = "以下是你的个人书库中与问题最相关的条目（自研RAG检索结果，优先级：语义相似度>关键词命中）：\n" + "\n".join(lines)
    return ctx, meta


# ---------- LLM 调用（流式） ----------
# 复用 OpenAI 客户端（连同底层 HTTP 连接池 / TLS 会话），避免每次问答都重新建连；
# 设置页更换 Base URL 或 API Key 后自动命中新缓存，旧客户端按 LRU 淘汰。
_clients = {}
_clients_lock = threading.Lock()
_CLIENTS_MAX = 4


def _client():
    base = get_setting("base_url") or "https://api.deepseek.com"
    key = get_setting("api_key") or "EMPTY"
    cache_key = (base, key)
    with _clients_lock:
        client = _clients.get(cache_key)
        if client is None:
            from openai import OpenAI
            client = OpenAI(api_key=key, base_url=base)
            while len(_clients) >= _CLIENTS_MAX:
                _, old = _clients.pop(next(iter(_clients)))
                try:
                    old.close()
                except Exception:
                    pass
            _clients[cache_key] = client
        else:
            # 触碰一次，维持 LRU 顺序（dict 保持插入顺序）。
            _clients[cache_key] = _clients.pop(cache_key)
        return client


def warmup():
    """启动阶段后台预热：提前导入 openai SDK 并建好当前配置的客户端。"""
    try:
        import openai  # noqa: F401
    except Exception:
        return False
    try:
        if configured():
            _client()
    except Exception:
        pass
    return True


def configured():
    return bool(get_setting("api_key") or "ollama" in (get_setting("base_url") or ""))


def chat_stream(messages, temperature=0.3):
    """流式生成器：逐块 yield 文本"""
    model = get_setting("model") or "deepseek-chat"
    resp = _client().chat.completions.create(
        model=model, messages=messages, temperature=temperature, stream=True)
    for chunk in resp:
        if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


def chat(messages, temperature=0.3):
    """非流式兜底"""
    model = get_setting("model") or "deepseek-chat"
    resp = _client().chat.completions.create(
        model=model, messages=messages, temperature=temperature)
    return resp.choices[0].message.content


def context_prompt(context_text, question, history=None):
    """组装多轮消息：系统角色 + 历史 + 当前问题"""
    sys = ("你是嵌入在个人书库里的阅读助手。回答必须基于下面提供的本地书库检索内容；"
           "内容中没有的信息要明确说不知道，不要编造。")
    msgs = [{"role": "system", "content": sys}]
    for h in (history[-8:] if isinstance(history, list) else []):
        if (isinstance(h, dict) and h.get("role") in ("user", "assistant")
                and isinstance(h.get("content"), str) and h["content"]):
            msgs.append({"role": h["role"], "content": h["content"]})
    ctx = context_text or ""
    tail = ctx[:6000]
    user = f"本地书库检索内容（可能为空）：\n{tail}\n\n用户问题：{question}"
    msgs.append({"role": "user", "content": user})
    return msgs


if __name__ == "__main__":
    # 命令行自测：python agent.py "我的第一本书"
    import sys, os
    sys.path.insert(0, os.path.dirname(__file__))
    import paths
    _VEC_DIR = str(paths.DATA_ROOT / "vector")
    q = sys.argv[1] if len(sys.argv) > 1 else "书"
    print("向量可用:", _VEC_OK)
    print("向量化结果:", index_all())
    ctx, meta = build_context(q)
    print("=== 检索上下文 ===")
    print(ctx or "(空)")
    print("=== 命中条目 ===")
    for m in meta:
        print("-", m["id"], m["title"], m.get("score"))
