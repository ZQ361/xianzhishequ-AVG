from sentence_transformers import SentenceTransformer
from agent.config.settings import MODEL_NAME, EMBED_DEVICE

class Embedder:
    def __init__(self):
        self.model = SentenceTransformer(
            MODEL_NAME,
            device=EMBED_DEVICE,
            local_files_only=True
        )

    def encode(self, texts):
        """返回向量列表"""
        return self.model.encode(texts, normalize_embeddings=True).tolist()
