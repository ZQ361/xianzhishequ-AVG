import json
import logging
from datetime import datetime
from pathlib import Path

from agent.config.settings import COLLECTION_NAME, JSON_PATH

# 日志配置
LOG_DIR = "logs"
PROGRESS_FILE = "embedding_progress.json"
LOG_FILE = f"qdrant_embed_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
class EmbeddingLogger:
    """日志和进度管理系统"""

    def __init__(self, log_dir=LOG_DIR, progress_file=PROGRESS_FILE):
        self.log_dir = Path(log_dir)
        self.progress_file = Path(progress_file)

        # 创建日志目录
        self.log_dir.mkdir(exist_ok=True)

        # 设置日志
        self.setup_logging()

        # 加载进度
        self.processed_files = self.load_progress()

        # 统计信息
        self.stats = {
            'total_files': 0,
            'processed': 0,
            'skipped': 0,
            'failed': 0,
            'start_time': datetime.now()
        }

    def setup_logging(self):
        """配置日志系统"""
        log_path = self.log_dir / LOG_FILE

        # 清除之前的handlers（避免重复）
        for handler in logging.root.handlers[:]:
            logging.root.removeHandler(handler)

        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_path, encoding='utf-8'),
                logging.StreamHandler()
            ]
        )

        self.logger = logging.getLogger(__name__)
        self.logger.info(f"日志文件: {log_path}")
        self.logger.info(f"进度文件: {self.progress_file}")

    def load_progress(self):
        """加载处理进度"""
        processed_files = set()

        if self.progress_file.exists():
            try:
                with open(self.progress_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    processed_files = set(data.get('processed_files', []))
                self.logger.info(f"加载了 {len(processed_files)} 个已处理文件")
            except Exception as e:
                self.logger.warning(f"加载进度文件失败: {e}")

        return processed_files

    def save_progress(self, file_path):
        """保存处理进度"""
        self.processed_files.add(file_path)

        try:
            with open(self.progress_file, 'w', encoding='utf-8') as f:
                json.dump({
                    'processed_files': list(self.processed_files),
                    'last_updated': datetime.now().isoformat(),
                    'total_processed': len(self.processed_files)
                }, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.logger.error(f"保存进度失败: {e}")

    def is_processed(self, file_path):
        """检查文件是否已处理"""
        return file_path in self.processed_files

    def log_start(self):
        """记录开始"""
        self.logger.info("=" * 60)
        self.logger.info("开始向量嵌入任务")
        self.logger.info(f"数据目录: {JSON_PATH}")
        self.logger.info(f"集合名称: {COLLECTION_NAME}")
        self.logger.info("=" * 60)

    def log_summary(self):
        """输出总结"""
        duration = (datetime.now() - self.stats['start_time']).total_seconds()

        self.logger.info("=" * 60)
        self.logger.info("嵌入任务完成!")
        self.logger.info(f"总文件数: {self.stats['total_files']}")
        self.logger.info(f"成功处理: {self.stats['processed']}")
        self.logger.info(f"跳过已处理: {self.stats['skipped']}")
        self.logger.info(f"处理失败: {self.stats['failed']}")
        self.logger.info(f"总耗时: {duration:.1f} 秒")

        if self.stats['processed'] > 0 and duration > 0:
            speed = self.stats['processed'] / duration
            self.logger.info(f"处理速度: {speed:.2f} 文件/秒")

        self.logger.info("=" * 60)
