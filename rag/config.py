"""路径与实验参数集中在这里，方便复现。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CORPUS = DATA / "corpus"
INDEX = DATA / "index"
INDEX_V2 = DATA / "index_v2"
MODELS = ROOT / "models"

# 整合后的书库（1,603 本书 + 5,022 篇论文）
LIBRARY = Path(r"D:\03-AI\codex\人工智能导论_大作业\语料库\书库")

BGE_M3 = MODELS / "bge-m3"
BGE_RERANKER = MODELS / "bge-reranker-v2-m3"

CHUNKS = CORPUS / "chunks_all.jsonl"
CATALOG = CORPUS / "catalog_raw.jsonl"

CHUNK_SIZE = 512
CHUNK_OVERLAP = 64
EMBED_BATCH = 16
MAX_LEN = 512
TOP_K = 20
