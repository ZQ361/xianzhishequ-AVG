MODEL_NAME = "BAAI/bge-large-zh-v1.5"
COLLECTION_NAME = "tech_docs"

QDRANT_HOST = "localhost"
QDRANT_PORT = 6333

OLLAMA_URL = "http://localhost:11434"
OLLAMA_MODEL = "deepseek-r1:1.5b"

EMBED_DEVICE = "cuda"  # 没GPU用 "cpu"

# 向量检索默认参数
SEARCH_TOP_K = 400
ARTICLE_TOP_K = 8
CHUNKS_PER_ARTICLE = 3
MIN_VECTOR_SCORE = 0.5
JSON_PATH = "C:\\Users\\zhouquan\\Downloads\\xianzhishequ_Ai-main\\xianzhishequ_Ai-main\\articles"