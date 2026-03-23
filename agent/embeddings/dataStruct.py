# =========================
# 数据结构
# =========================
from dataclasses import dataclass
from typing import List


@dataclass
class CodeDoc:
    doc_type: str            # "code"
    title: List[str]
    description: str
    language: str
    content: str             # code
    source: str
    article_tags:List[str]


@dataclass
class TextDoc:
    doc_type: str            # "text"
    title: List[str]
    content: str
    source: str
    article_tags: List[str]