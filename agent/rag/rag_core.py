from agent.embeddings.embedder import Embedder
from agent.qdrant_client_wrapper.client import QdrantWrapper
from agent.llm_client_wrapper.ollama_client import OllamaClient
from agent.rag.aggregator import aggregate_by_article_with_quality
from agent.rag.context_builder import build_intelligent_context
from agent.rag.prompt_generator import generate_smart_prompt
from agent.rag.utils import extract_cve_ids, calculate_confidence
from agent.config.settings import SEARCH_TOP_K, ARTICLE_TOP_K, CHUNKS_PER_ARTICLE, MIN_VECTOR_SCORE

embedder = Embedder()
qdrant = QdrantWrapper()
llm = OllamaClient()

def rag_prepare_prompt(user_query: str) -> dict:
    query_vector = embedder.encode(user_query)
    query_cves = extract_cve_ids(user_query)
    has_cve = len(query_cves) > 0

    results_title = qdrant.query_by_chunk_type(
        query_vector, "title",
        top_k=SEARCH_TOP_K,
        cve_ids=query_cves if has_cve else None
    )
    results_content = qdrant.query_by_chunk_type(
        query_vector, "content",
        top_k=SEARCH_TOP_K,
        cve_ids=query_cves if has_cve else None
    )

    all_results = results_title + results_content
    if not all_results:
        return {
            "prompt": None,
            "related_articles": [],
            "confidence": "low",
            "sources_used": 0
        }

    articles = aggregate_by_article_with_quality(all_results)[:ARTICLE_TOP_K]

    context_text, metadata, has_info, used_chunks = build_intelligent_context(
        articles,
        max_chunks=CHUNKS_PER_ARTICLE * ARTICLE_TOP_K,
        min_vector_score=MIN_VECTOR_SCORE
    )

    prompt = generate_smart_prompt(user_query, context_text, metadata, has_info)

    used_sources = {a["source"] for a in articles if a.get("chunks")}
    confidence = calculate_confidence(articles, used_sources)

    return {
        "prompt": prompt,
        "related_articles": [
            {
                "article_id": a["source"],
                "title": a["title"],
                "vector_score": a["max_score"]
            }
            for a in articles if a["source"] in used_sources
        ],
        "confidence": confidence,
        "sources_used": len(used_sources)
    }


def rag_query(user_query: str) -> dict:
    result = rag_prepare_prompt(user_query)
    if not result["prompt"]:
        return {
            "answer": "未找到相关资料",
            "related_articles": [],
            "confidence": "low",
            "sources_used": 0
        }

    answer = llm.generate(result["prompt"],max_tokens=8192)
    result["answer"] = answer
    return result

