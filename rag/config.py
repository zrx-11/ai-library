"""路径与实验参数集中在这里，方便复现。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CORPUS = DATA / "corpus"
INDEX = DATA / "index"
MODELS = ROOT / "models"

BGE_M3 = MODELS / "bge-m3"
BGE_RERANKER = MODELS / "bge-reranker-v2-m3"

CHUNKS = CORPUS / "chunks_all.jsonl"
CATALOG = CORPUS / "catalog_raw.jsonl"

CHUNK_SIZE = 512
CHUNK_OVERLAP = 64
EMBED_BATCH = 16
MAX_LEN = 512
TOP_K = 20
