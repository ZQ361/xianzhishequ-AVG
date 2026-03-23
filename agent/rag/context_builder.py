from typing import List, Tuple, Dict


def build_intelligent_context(
    articles: List[Dict],
    max_chunks: int = 6,
    min_vector_score: float = 0.6
) -> Tuple[str, str, bool, int]:
    """
    智能构建上下文
    - 向量相似度决定是否进入上下文
    """

    context_blocks = []
    metadata_info = []
    total_chunks = 0

    for art_idx, art in enumerate(articles):

        chunks = art.get("chunks", [])
        if not chunks:
            continue

        # 只保留语义相似度够高的
        chunks = [
            c for c in chunks
            if c.get("score", 0) >= min_vector_score
        ]

        if not chunks:
            continue

        # 关键改动：只按 vector score 排序
        sorted_chunks = sorted(
            chunks,
            key=lambda x: x["score"],
            reverse=True
        )

        for chunk_idx, chunk in enumerate(sorted_chunks):
            if total_chunks >= max_chunks:
                break

            block = f"""文章{art_idx + 1}-段落{chunk_idx + 1}:
                    文章标题：{art.get('title', '')}
                    文章标签：{', '.join(art.get('article_tags', []))}
                    向量相似度：{chunk['score']:.3f}
                    内容类型：{chunk.get('doc_type', '')}
                    内容：
                    {chunk.get('content', '')}
                    """
            context_blocks.append(block.strip())
            metadata_info.append(
                f"文章{art_idx + 1}-段落{chunk_idx + 1}: "
                f"vec={chunk['score']:.2f}"
            )

            total_chunks += 1

    has_relevant_info = total_chunks > 0

    if not has_relevant_info:
        return "", "未使用任何资料段落", False, 0

    context_text = ("\n".join(context_blocks))
    metadata = f"使用了 {total_chunks} 个段落\n" + "\n".join(metadata_info)

    return context_text, metadata, True, total_chunks
