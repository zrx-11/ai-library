"""lightweight.py — 2 核 4G 服务器轻量模式开关与远程 embedding 适配。

设置 AILIB_LIGHTWEIGHT=1 后：
- 书库检索（rag/，bge-m3 + 交叉编码器）不加载、不预热，接口返回明确的禁用说明；
- 内嵌 Agent 的 L2 向量检索不再使用本地 fastembed；如果填了 AILIB_EMBEDDING_*
  且安装了 chromadb，则改用远程 OpenAI 兼容 embedding API，否则自动退回 L1 关键词检索；
- 题目 OCR 不加载本地视觉模型，图片仍可上传存档；
- 上传书籍不再自动追加索引、启动时不再批量补封面。

远程 embedding 复用 DeepTutor 的同一组配置，均通过环境变量提供（不要写进仓库）：
  AILIB_EMBEDDING_BASE_URL   完整 /embeddings 地址，或 /v1 结尾的 base
  AILIB_EMBEDDING_API_KEY    供应商 key，可留空（无鉴权的自建服务）
  AILIB_EMBEDDING_MODEL      默认 BAAI/bge-m3
"""
from __future__ import annotations

import os

import requests


def enabled() -> bool:
    return (os.environ.get("AILIB_LIGHTWEIGHT") or "").strip().lower() in (
        "1", "true", "yes", "on")


def normalize_embedding_endpoint(base: str) -> str:
    """把用户填的 base 规范成完整的 /embeddings 端点。"""
    url = (base or "").strip().rstrip("/")
    if not url:
        return ""
    if url.endswith("/embeddings"):
        return url
    if url.endswith("/v1"):
        return url + "/embeddings"
    return url + "/v1/embeddings"


def embedding_config() -> dict | None:
    base = (os.environ.get("AILIB_EMBEDDING_BASE_URL") or "").strip()
    if not base:
        return None
    return {
        "endpoint": normalize_embedding_endpoint(base),
        "api_key": (os.environ.get("AILIB_EMBEDDING_API_KEY") or "").strip(),
        "model": (os.environ.get("AILIB_EMBEDDING_MODEL") or "BAAI/bge-m3").strip(),
    }


def embedding_configured() -> bool:
    return embedding_config() is not None


def embed_texts(texts: list[str], timeout: int = 60) -> list[list[float]]:
    """调用 OpenAI 兼容 /embeddings，返回与输入顺序一致的向量列表。"""
    cfg = embedding_config()
    if not cfg:
        raise RuntimeError(
            "未配置远程 embedding：请设置 AILIB_EMBEDDING_BASE_URL / AILIB_EMBEDDING_API_KEY / AILIB_EMBEDDING_MODEL")
    docs = [str(t) for t in texts]
    if not docs:
        return []
    headers = {"Content-Type": "application/json"}
    if cfg["api_key"]:
        headers["Authorization"] = "Bearer " + cfg["api_key"]
    payload = {"model": cfg["model"], "input": docs}
    try:
        resp = requests.post(cfg["endpoint"], headers=headers, json=payload, timeout=timeout)
    except requests.RequestException as e:
        raise RuntimeError(f"embedding API 请求失败：{type(e).__name__}: {e}") from e
    if resp.status_code >= 400:
        # 不回显响应正文，避免供应商报错里带出请求头或内部信息
        raise RuntimeError(f"embedding API 返回 HTTP {resp.status_code}")
    try:
        body = resp.json()
    except ValueError as e:
        raise RuntimeError("embedding API 返回的不是 JSON") from e
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, list) or not data:
        raise RuntimeError("embedding API 响应缺少 data 字段")
    try:
        ordered = sorted(data, key=lambda x: int(x.get("index", 0)))
        embs = [[float(v) for v in item["embedding"]] for item in ordered]
    except Exception as e:
        raise RuntimeError("embedding API 响应格式无法解析") from e
    if len(embs) != len(docs):
        raise RuntimeError(f"embedding 数量不匹配：发送 {len(docs)} 条，返回 {len(embs)} 条")
    return embs