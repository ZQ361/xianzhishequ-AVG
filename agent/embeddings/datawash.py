# datawash.py
"""
在向量化之前，对原始博客数据进行清洗和结构化处理
输出：CodeDoc / TextDoc
"""
import json
import logging
import os
import re
import sqlite3
from datetime import datetime
from typing import List, Optional, Tuple

from agent.embeddings.utils import is_meaningless_text
from agent.llm_client_wrapper.ollama_client import OllamaClient
from agent.embeddings.dataStruct import CodeDoc, TextDoc


# =========================
# Markdown 解析
# =========================

IMAGE_PATTERN = re.compile(r'!\[[^\]]*\]\([^)]+\)')
LINK_PATTERN = re.compile(r'\[([^\]]+)\]\(([^)]+)\)')
URL_PATTERN = re.compile(r'https?://\S+')
CODE_LIKE_PATTERN = re.compile(
    r'(;|\{|\}|\(|\)|=|->|=>|\bfunction\b|\bclass\b|\bvar\b|\bif\b|\bfor\b)'
)

def looks_like_code(code: str) -> bool:
    """
    判断是否真的像代码，而不是 payload / 符号表 / 文本
    """
    if len(code.strip()) < 20:
        return False

    # 行数太少 + 无代码特征
    if len(code.splitlines()) <= 2 and not CODE_LIKE_PATTERN.search(code):
        return False

    return True

def classify_code_block(code: str) -> str:
    """
    通用版代码块分类：
    - code: 明显是程序代码 / 脚本 / 配置等
    - payload: 含有特殊标记或容易被复用的模板、指令、命令等
    - rule: 其它文本片段、规则、列表、说明等
    """
    code_lower = code.lower().strip()

    # 1️⃣ 特殊标记 / 模板 / 指令 / 命令类 → payload
    # 这里宽泛匹配数字、占位符、尖括号、关键字等
    payload_indicators = [
        "<", ">", "{", "}", "$", "%",  # 占位符 / 模板
        "alert(", "print(", "echo ", "curl ", "wget ",  # 命令或脚本执行
        "#!", "import ", "def ", "function ", "class ",  # 编程语言特征
    ]
    if any(ind in code_lower for ind in payload_indicators):
        return "payload"

    # 2️⃣ 真的像代码 → code
    if looks_like_code(code):
        return "code"

    # 3️⃣ 其他 → rule / 文本说明
    return "rule"



def clean_markdown_line(line: str) -> str:
    """
    清洗一行 Markdown：
    - 删除图片
    - 链接保留文本
    - 删除裸 URL
    """
    # 删除图片
    line = IMAGE_PATTERN.sub("", line)

    # [text](url) → text
    line = LINK_PATTERN.sub(r"\1", line)

    # 删除裸 URL
    line = URL_PATTERN.sub("", line)

    return line.strip()

def parse_markdown(md_text: str):
    """
    解析 Markdown（自动去除图片）
    返回：
      titles: [(line_no, title)]
      paragraphs: [(line_no, text)]
      code_blocks: [(line_no, language, code)]
    """
    titles = []
    paragraphs = []
    code_blocks = []

    lines = md_text.splitlines()
    buffer = []

    in_code = False
    code_lang = ""
    code_buf = []

    for idx, line in enumerate(lines):
        line_no = idx + 1

        # ========== 代码块 ==========
        if line.strip().startswith("```"):
            if not in_code:
                in_code = True
                code_lang = line.strip().replace("```", "").strip() or "text"
                code_buf = []
            else:
                in_code = False
                code_blocks.append((line_no, code_lang, "\n".join(code_buf)))
            continue

        if in_code:
            code_buf.append(line)
            continue

        # ========== 去除图片 ==========
        # 整行是图片，直接跳过
        if IMAGE_PATTERN.fullmatch(line.strip()):
            continue

        # 删除无意义的部分
        line = clean_markdown_line(line)

        # ========== 标题 ==========
        if line.startswith("#"):
            if buffer:
                paragraphs.append((line_no, " ".join(buffer)))
                buffer = []
            titles.append((line_no, line.strip()))
            continue

        # ========== 段落 ==========
        if line:
            buffer.append(line)
        else:
            if buffer:
                paragraphs.append((line_no, " ".join(buffer)))
                buffer = []

    # 收尾
    if buffer:
        paragraphs.append((line_no, " ".join(buffer)))

    return titles, paragraphs, code_blocks


# =========================
# 构建 CodeDoc / TextDoc
# =========================

def clean_md_title(md_title: str) -> str:
    """清理 Markdown 标题符号"""
    t = re.sub(r'[*#]', '', md_title)
    return t.strip()

def title_level(md_title: str) -> int:
    """返回 Markdown 标题层级，# 一级标题 -> 1"""
    match = re.match(r'^(#+)', md_title)
    if match:
        return len(match.group(1))
    return 0  # 普通文本不是标题

def find_title_hierarchy(titles: List[Tuple[int, str]], line_no: int) -> List[str]:
    """
    返回当前行号对应的标题层级，例如 ['学习笔记', '漏洞分析']
    确保文章主标题（一级标题）不会丢失
    """
    hierarchy = []
    stack = []

    for t_no, title in titles:
        if t_no >= line_no:
            break

        # 计算层级，清理 Markdown 符号
        lvl = title_level(title)
        clean_title = clean_md_title(title)

        # 一级标题一定放在最底层（主标题）
        if lvl == 1 and not stack:
            stack.append((lvl, clean_title))
            continue

        # 弹出栈里层级 >= 当前层级的标题
        while stack and stack[-1][0] >= lvl:
            stack.pop()

        stack.append((lvl, clean_title))

    hierarchy = [t[1] for t in stack]

    # 如果 stack 空，取第一个标题作为主标题
    if not hierarchy and titles:
        hierarchy = [clean_md_title(titles[0][1])]
    # 如果第一个title不是一级标题，强制加上
    elif clean_md_title(titles[0][1]) not in hierarchy:
        hierarchy = [clean_md_title(titles[0][1])] + hierarchy
    return hierarchy or ["Untitled"]


def find_nearest_paragraph(paragraphs, line_no) -> Optional[str]:
    for p_no, text in reversed(paragraphs):
        if p_no < line_no and not is_meaningless_text(text):
            return text[:300]
    return None

def merge_paragraphs(paragraphs, min_len=150):
    merged = []
    buf = ""
    start_line = None

    for line_no, text in paragraphs:
        if is_meaningless_text(text):
            continue

        if not buf:
            buf = text
            start_line = line_no
        else:
            buf += " " + text

        if len(buf) >= min_len:
            merged.append((start_line, buf))
            buf = ""
            start_line = None

    if buf:
        merged.append((start_line, buf))

    return merged

def build_docs(md_text: str, source: str, article_tags: Optional[List[str]] = None) -> List:
    titles, paragraphs, code_blocks = parse_markdown(md_text)
    paragraphs = merge_paragraphs(paragraphs)

    docs = []
    desc_gen = OllamaClient()


    # 1️⃣ 处理代码块
    for line_no, lang, code in code_blocks:
        title = find_title_hierarchy(titles, line_no)
        prompt = f"""
        你是安全技术文档助手。
        请用一句话概括下面内容的“用途或角色”，不要评价危险性。

        要求：
        - 如果是程序代码：说明它做什么
        - 如果是攻击 payload / bypass：说明用于什么攻击或测试
        - 如果是规则 / 列表：说明这是哪类规则
        - 如果无法判断：输出“这不是代码”

        内容：
        {code}
        """

        description = desc_gen.generate(
            prompt=prompt,
            temperature=0.3,
            max_tokens=150
        ).strip().replace("\n", " ")
        description = description or "代码片段"
        code_type = classify_code_block(code)

        docs.append(CodeDoc(
            doc_type=code_type,
            title=title,
            description=description,
            language=lang,
            content=code,
            source=source,
            article_tags=article_tags
        ))

    # 2️⃣ 处理纯文本（非代码解释）
    for line_no, text in paragraphs:
        if is_meaningless_text(text):
            continue

        title = find_title_hierarchy(titles, line_no)
        docs.append(TextDoc(
            doc_type="text",
            title=title,
            content=text,
            source=source,
            article_tags=article_tags
        ))

    return docs


# =========================
# 对外主入口
# =========================

def wash_markdown(md_text: str, source: str, article_tags: Optional[List[str]] = None) -> List:
    """
    主入口：
    输入 Markdown
    输出：结构化文档列表
    """
    return build_docs(md_text, source, article_tags)


# =========================
# 数据库操作
# =========================
_db_connection = None

def get_db_connection():
    """获取或创建数据库连接"""
    global _db_connection
    if _db_connection is None:
        _db_connection = sqlite3.connect(
            'D:\\Project\\xianzhishequ\\final_xianzhishequ\\client\\crawler.db',
            check_same_thread=False  # 允许多线程使用
        )
    return _db_connection


def get_article_tags(article_id: int) -> List[str]:
    """获取文章标签"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT category_name FROM articles WHERE id=?", (article_id,))
        result = cursor.fetchone()

        if result and result[0]:
            # 如果是JSON格式，可以解析，否则直接返回
            try:
                import json
                tags = json.loads(result[0])
                return tags if isinstance(tags, list) else [result[0]]
            except:
                return [result[0]]
        return []

    except Exception as e:
        print(f"获取标签失败 (文章{article_id}): {e}")
        return []
    # 注意：这里不关闭连接！


# 程序结束时关闭连接
def close_db_connection():
    """关闭数据库连接"""
    global _db_connection
    if _db_connection:
        _db_connection.close()
        _db_connection = None

MD_DIR = "D:\\Project\\xianzhishequ\\final_xianzhishequ\\client\\articles"


# ======================
# 日志配置
# ======================
def setup_logger(log_dir="logs"):
    """设置日志"""
    os.makedirs(log_dir, exist_ok=True)

    # 日志文件名包含日期
    log_file = os.path.join(log_dir, f"chunking_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")

    # 配置日志
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file, encoding='utf-8'),
            logging.StreamHandler()  # 同时输出到控制台
        ]
    )

    return logging.getLogger(__name__), log_file


# ======================
# 进度跟踪和断点续传
# ======================
class ProgressTracker:
    def __init__(self, progress_file="progress.json"):
        self.progress_file = progress_file
        self.processed_files = set()
        self.load_progress()

    def load_progress(self):
        """加载之前的处理进度"""
        try:
            if os.path.exists(self.progress_file):
                with open(self.progress_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.processed_files = set(data.get('processed_files', []))
                logging.info(f"已加载进度，{len(self.processed_files)} 个文件已处理")
            else:
                logging.info("无历史进度，从头开始")
        except Exception as e:
            logging.warning(f"加载进度文件失败: {e}")
            self.processed_files = set()

    def save_progress(self, file_path):
        """保存处理进度"""
        self.processed_files.add(file_path)
        try:
            with open(self.progress_file, 'w', encoding='utf-8') as f:
                json.dump({
                    'processed_files': list(self.processed_files),
                    'last_updated': datetime.now().isoformat()
                }, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logging.error(f"保存进度失败: {e}")

    def is_processed(self, file_path):
        """检查文件是否已处理"""
        return file_path in self.processed_files

    def get_progress_info(self):
        """获取进度信息"""
        return len(self.processed_files)


# def test_chunking():
#     with open(os.path.join(MD_DIR, "4","index.md"), 'r', encoding='utf-8') as f:
#         md = f.read()
#     docs = wash_markdown(md, source="2", article_tags=["article_tags"])
#     for doc in docs:
#         print(doc)

# ======================
# 主程序
# ======================
if __name__ == "__main__":
    # 初始化日志和进度跟踪
    logger, log_file = setup_logger()
    tracker = ProgressTracker()

    logger.info(f"日志文件: {log_file}")
    logger.info(f"开始处理目录: {MD_DIR}")
    logger.info(f"已处理文件数: {tracker.get_progress_info()}")

    # 统计信息
    stats = {
        'total_files': 0,
        'processed_files': 0,
        'skipped_files': 0,
        'failed_files': 0,
        'start_time': datetime.now()
    }

    try:
        for root, dirs, files in os.walk(MD_DIR):
            # 按数值排序目录
            dirs.sort(key=lambda x: int(x) if x.isdigit() else x)

            for file in sorted(files):
                if not file.endswith(".md"):
                    continue

                stats['total_files'] += 1
                file_path = os.path.join(root, file)

                # 检查是否已处理
                if tracker.is_processed(file_path):
                    logger.debug(f"跳过已处理文件: {file_path}")
                    stats['skipped_files'] += 1
                    continue

                # 尝试处理文件
                try:
                    logger.info(f"处理文件 ({stats['processed_files'] + 1}/{stats['total_files']}): {file_path}")

                    # 读取文件
                    with open(file_path, "r", encoding="utf-8") as f:
                        md = f.read()

                    # 提取文章ID
                    try:
                        article_id = int(file_path.split("\\")[-2])
                    except (ValueError, IndexError) as e:
                        logger.error(f"提取文章ID失败: {file_path} - {e}")
                        stats['failed_files'] += 1
                        continue

                    # 获取标签
                    try:
                        article_tags = get_article_tags(article_id)
                        logger.debug(f"文章 {article_id} 标签: {article_tags}")
                    except Exception as e:
                        logger.warning(f"获取标签失败: {e}")
                        article_tags = []

                    # 处理markdown
                    docs = wash_markdown(md, source=file_path.split("\\")[-2], article_tags=article_tags)

                    # 保存chunks
                    save_path = file_path.replace(".md", "_chunks.json")
                    with open(save_path, "w", encoding="utf-8") as f:
                        json.dump([d.__dict__ for d in docs], f, ensure_ascii=False, indent=4)

                    # 更新进度
                    tracker.save_progress(file_path)
                    stats['processed_files'] += 1

                    logger.info(f"✓ 完成: {save_path} ({len(docs)} 个chunks)")

                    # 每处理10个文件显示一次进度
                    if stats['processed_files'] % 10 == 0:
                        logger.info(f"进度: 已处理 {stats['processed_files']}/{stats['total_files']} 个文件")

                except Exception as e:
                    logger.error(f"处理文件失败: {file_path} - {e}")
                    stats['failed_files'] += 1
                    # 可以选择记录失败文件
                    with open("failed_files.log", "a", encoding="utf-8") as f:
                        f.write(f"{datetime.now()} - {file_path} - {str(e)}\n")

    except KeyboardInterrupt:
        logger.info("用户中断处理，进度已保存")
    except Exception as e:
        logger.error(f"处理过程发生错误: {e}")
    finally:
        # 输出统计信息
        end_time = datetime.now()
        duration = (end_time - stats['start_time']).total_seconds()

        logger.info("=" * 50)
        logger.info("处理完成!")
        logger.info(f"总文件数: {stats['total_files']}")
        logger.info(f"成功处理: {stats['processed_files']}")
        logger.info(f"跳过已处理: {stats['skipped_files']}")
        logger.info(f"处理失败: {stats['failed_files']}")
        logger.info(f"总耗时: {duration:.2f} 秒")
        logger.info(f"平均速度: {stats['processed_files'] / duration:.2f} 文件/秒" if duration > 0 else "N/A")
        logger.info(f"进度文件: {tracker.progress_file}")
        logger.info(f"日志文件: {log_file}")
        logger.info("=" * 50)
