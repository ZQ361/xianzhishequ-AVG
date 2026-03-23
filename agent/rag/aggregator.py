from collections import defaultdict


def aggregate_by_article_with_quality(search_results):
    """
    聚合chunk为文章，并进行质量评估
    """
    articles = defaultdict(lambda: {
        "source": None,
        "title": None,
        "article_tags": [],
        "max_score": 0.0,
        "avg_score": 0.0,
        "total_relevance": 0.0,
        "chunks": [],
        "relevant_chunks": []
    })

    for r in search_results:
        payload = r.payload
        source = payload.get("source")

        # 评估这个chunk的相关性
        content = payload.get("content", "")

        article = articles[source]
        if not article["source"]:
            article["source"] = source
            article["title"] = payload.get("title")
            article["article_tags"] = payload.get("article_tags", [])

        chunk_data = {
            "score": r.score,
            "content": content,
            "description": payload.get("description"),
            "doc_type": payload.get("doc_type"),
            "language": payload.get("language"),

        }

        article["chunks"].append(chunk_data)

        article["max_score"] = max(article["max_score"], r.score)

    # 计算平均相关性,所有chunk的score平均值
    for source, article in articles.items():
        if article["chunks"]:
            article["avg_score"] = sum(
                c["score"] for c in article["chunks"]
            ) / len(article["chunks"])

    # 按综合评分排序：相关chunk数量 * 平均相关性 * 最高分
    def article_sort_key(art):
        return art["max_score"]

    return sorted(articles.values(), key=article_sort_key, reverse=True)