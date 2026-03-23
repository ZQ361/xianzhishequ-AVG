from qdrant_client import QdrantClient
from qdrant_client.grpc import Distance, PointStruct
from qdrant_client.http.models import MatchAny
from qdrant_client.models import Filter, FieldCondition, MatchValue
from qdrant_client.models import VectorParams, Distance, PointStruct

from agent.config.settings import COLLECTION_NAME
from agent.config.settings import QDRANT_HOST, QDRANT_PORT
from agent.embeddings.EmbeddingLogger import EmbeddingLogger


class QdrantWrapper:
    def __init__(self):
        self.client = QdrantClient(
            host=QDRANT_HOST,
            port=QDRANT_PORT
        )
        self.logger = EmbeddingLogger()

    def query_by_chunk_type(
        self,
        vector: list,
        chunk_type: str,
        top_k: int = 12,
        cve_ids: list | None = None
    ):
        must_conditions = [
            FieldCondition(
                key="chunk_type",
                match=MatchValue(value=chunk_type)
            )
        ]

        if cve_ids:
            must_conditions.append(
                FieldCondition(
                    key="cve_ids",
                    match=MatchAny(any=cve_ids)
                )
            )

        result = self.client.query_points(
            collection_name=COLLECTION_NAME,
            query=vector,
            limit=top_k,
            score_threshold=0.45,
            query_filter=Filter(must=must_conditions),
            with_payload=True,
        )

        return result.points

    def init_qdrant(self):
        """初始化Qdrant集合"""
        try:
            # 删除旧集合
            try:
                self.client.delete_collection(COLLECTION_NAME)
                self.logger.logger.info("✅ 旧集合已删除")
            except Exception as e:
                self.logger.logger.debug(f"删除旧集合失败（可能不存在）: {e}")

            # 创建新集合
            self.client.recreate_collection(
                collection_name=COLLECTION_NAME,
                vectors_config=VectorParams(
                    size=1024,
                    distance=Distance.COSINE
                )
            )
            self.logger.logger.info(f"✅ 集合 '{COLLECTION_NAME}' 创建成功")
            return True

        except Exception as e:
            self.logger.logger.error(f"初始化Qdrant失败: {e}")
            return False

    def write_to_qdrant(self, points, batch_size=32):
        """写入数据到Qdrant"""
        try:
            total_points = len(points)

            for i in range(0, total_points, batch_size):
                batch = points[i:i + batch_size]

                # 转换为PointStruct
                point_structs = []
                for point in batch:
                    point_structs.append(PointStruct(
                        id=point["id"],
                        vector=point["vector"],
                        payload=point["payload"]
                    ))

                self.client.upsert(
                    collection_name=COLLECTION_NAME,
                    points=point_structs,
                    wait=True
                )

                processed = min(i + batch_size, total_points)
                self.logger.logger.debug(f"  已上传: {processed}/{total_points} 个向量")

            self.logger.logger.info(f"✅ 上传完成: {total_points} 个向量")
            return True

        except Exception as e:
            self.logger.logger.error(f"写入Qdrant失败: {e}")
            return False


