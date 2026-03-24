from agent.rag.rag_core import rag_query

if __name__ == "__main__":
    queries = ["CVE-2017-15688", "SQL注入和XSS区别"]
    for q in queries:
        print("="*40)
        print(f"查询: {q}")
        result = rag_query(q)
        print(f"置信度: {result['confidence']}")
        print(f"相关文章数: {len(result['related_articles'])}")
        print(f"回答:\n{result['answer']}")
        print(f"over")