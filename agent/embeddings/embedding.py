import json
import os
import uuid
from datetime import datetime

from agent.config.settings import COLLECTION_NAME, JSON_PATH
from agent.embeddings.EmbeddingLogger import EmbeddingLogger
from agent.embeddings.embedder import Embedder
from agent.qdrant_client_wrapper.client import QdrantWrapper
from agent.rag.utils import extract_cve_ids


# ======================
# 主处理函数
# ======================
def process_json_file(file_path, model: Embedder):
    """处理单个JSON文件（标题和正文分开嵌入）"""
    try:
        logger.stats['total_files'] += 1

        # 检查是否已处理
        if logger.is_processed(file_path):
            logger.stats['skipped'] += 1
            logger.logger.info(f"⏭️  跳过已处理: {file_path}")
            return None

        # 读取JSON文件
        logger.logger.info(f"📖 处理文件 ({logger.stats['processed'] + 1}/{logger.stats['total_files']}): {file_path}")

        with open(file_path, "r", encoding="utf-8") as f:
            docs = json.load(f)

        if not docs:
            logger.logger.warning(f"⚠️  文件为空: {file_path}")
            return None

        points = []
        for doc in docs:
            try:
                # ========= 统一抽取 CVE（标题 + 描述 + 正文） =========
                raw_title = " | ".join(doc.get("title", []))
                raw_desc = doc.get("description", "")
                raw_content = doc.get("content", "")

                cve_ids = extract_cve_ids(raw_title, raw_desc, raw_content)

                # ======================
                # 1️⃣ 标题向量（只保留语义）
                # ======================
                if raw_title:
                    title_vector = model.encode(raw_title)

                    points.append({
                        "id": str(uuid.uuid4()),
                        "vector": title_vector,
                        "payload": {
                            **doc,
                            "chunk_type": "title",
                            "file_path": file_path,
                            "cve_ids": cve_ids,  # ✅ 多 CVE
                            "embed_text": raw_title,
                            "embed_timestamp": datetime.now().isoformat()
                        }
                    })

                # ======================
                # 2️⃣ 正文向量
                # ======================
                content_text = raw_desc if raw_desc else raw_content

                if content_text:
                    content_vector = model.encode(content_text)

                    points.append({
                        "id": str(uuid.uuid4()),
                        "vector": content_vector,
                        "payload": {
                            **doc,
                            "chunk_type": "content",
                            "file_path": file_path,
                            "cve_ids": cve_ids,
                            "embed_text": content_text,
                            "embed_timestamp": datetime.now().isoformat()
                        }
                    })

            except Exception as e:
                logger.logger.warning(f"⚠️  文档处理失败: {e}")
                continue

        if not points:
            logger.logger.warning(f"⚠️  文件未生成有效向量: {file_path}")
            return None

        # 更新进度
        logger.save_progress(file_path)
        logger.stats['processed'] += 1

        logger.logger.info(f"✅ 处理完成: {len(points)} 个向量（标题+正文）")
        return points

    except json.JSONDecodeError as e:
        logger.logger.error(f"❌ JSON解析失败: {file_path} - {e}")
        logger.stats['failed'] += 1
        return None
    except Exception as e:
        logger.logger.error(f"❌ 处理文件失败: {file_path} - {e}")
        logger.stats['failed'] += 1
        return None

IS_INIT = False
# ======================
# 主程序
# ======================
if __name__ == "__main__":
    # 初始化日志系统
    logger = EmbeddingLogger()
    logger.log_start()

    try:
        # 初始化模型
        logger.logger.info("加载模型中...")
        model = Embedder()
        logger.logger.info("✅ 模型加载完成")

        # 初始化Qdrant
        logger.logger.info("连接Qdrant...")
        qdrant_wrapper = QdrantWrapper()
        if IS_INIT:
            qdrant_wrapper.init_qdrant()
            exit(0)
        # 测试连接
        try:
            collections = qdrant_wrapper.client.get_collections()
            logger.logger.info(f"✅ Qdrant连接成功，共 {len(collections.collections)} 个集合")
        except Exception as e:
            logger.logger.error(f"❌ Qdrant连接失败: {e}")
            logger.logger.info("请确保Qdrant服务正在运行")
            exit(1)

        # 收集所有JSON文件
        all_json_files = []
        for root, dirs, files in os.walk(JSON_PATH):
            # 按数值排序目录
            dirs.sort(key=lambda x: int(x) if x.isdigit() else x)

            for file in sorted(files):
                if file.endswith(".json") and "chunks" in file:
                    file_path = os.path.join(root, file)
                    all_json_files.append(file_path)

        logger.logger.info(f"找到 {len(all_json_files)} 个JSON文件")

        # 处理文件
        all_points = []
        for file_path in all_json_files:
            # 处理单个文件
            points = process_json_file(file_path, model)

            if points:
                all_points.extend(points)

                # 每处理5个文件或积累一定数量后批量写入
                if len(all_points) >= 100:
                    logger.logger.info(f"批量写入 {len(all_points)} 个向量...")
                    if qdrant_wrapper.write_to_qdrant(all_points):
                        all_points = []  # 清空缓存

        # 写入剩余的点
        if all_points:
            logger.logger.info(f"写入剩余的 {len(all_points)} 个向量...")
            qdrant_wrapper.write_to_qdrant(all_points)

        # 验证结果
        try:
            count = qdrant_wrapper.client.count(COLLECTION_NAME, exact=True).count
            logger.logger.info(f"✅ 最终向量数量: {count}")
        except Exception as e:
            logger.logger.warning(f"验证向量数量失败: {e}")

        # 输出总结
        logger.log_summary()

    except KeyboardInterrupt:
        logger.logger.warning("⚠️  用户中断操作")
        logger.logger.info("进度已保存，下次运行将从断点继续")
    except Exception as e:
        logger.logger.error(f"❌ 程序运行出错: {e}")
        logger.logger.info("部分进度已保存")
    finally:
        # 最终统计
        if 'stats' in locals():
            logger.log_summary()