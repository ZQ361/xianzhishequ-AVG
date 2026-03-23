import re

CVE_PATTERN = re.compile(r"CVE-\d{4}-\d{4,7}", re.IGNORECASE)

def extract_cve_ids(*texts):
    cves = set()
    for text in texts:
        if text:
            cves.update(CVE_PATTERN.findall(text))
    return list(cves)


def calculate_confidence(articles, used_chunk_sources, min_vector_score=0.6):
    if not used_chunk_sources:
        return "low"

    used_articles = [art for art in articles if art.get("source") in used_chunk_sources]
    used_chunk_count = 0
    max_vector_score = 0.0

    for art in used_articles:
        for c in art.get("chunks", []):
            if c.get("score", 0) >= min_vector_score:
                used_chunk_count += 1
                max_vector_score = max(max_vector_score, c.get("score", 0))

    if max_vector_score >= 0.75 and used_chunk_count >= 3:
        return "high"
    elif max_vector_score >= 0.65 and used_chunk_count >= 1:
        return "medium"
    else:
        return "low"