import json

from fastapi import FastAPI
from pydantic import BaseModel
from typing import List, Dict, Any

from starlette.middleware.cors import CORSMiddleware
from starlette.responses import StreamingResponse

from agent.rag.rag_core import rag_query, llm, rag_prepare_prompt

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 或者只允许 WebUI 容器地址
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
class Message(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    model: str
    messages: List[Message]
    stream: bool = False

class QueryRequest(BaseModel):
    query: str

@app.post("/chat/completions")
def chat_completions(req: ChatRequest):
    user_msg = req.messages[-1].content
    # 如果不是流式，走你已有的逻辑
    if not getattr(req, "stream", False):
        return chat_completions_non_stream(req)

    # ========= 流式 =========
    rag_info = rag_prepare_prompt(user_msg)
    def event_generator():
        # 1️⃣ 先走 RAG，获取 prompt 和引用文章信息
        prompt = rag_info["prompt"]
        related_articles = rag_info.get("related_articles", [])
        confidence = rag_info.get("confidence", "low")
        sources_used = rag_info.get("sources_used", 0)

        if not prompt:
            # 没找到资料，直接返回
            data = {
                "id": "rag-local-001",
                "object": "chat.completion.chunk",
                "choices": [
                    {
                        "index": 0,
                        "delta": {"content": "未找到相关资料"},
                        "finish_reason": "stop"
                    }
                ],
                "metadata": {"related_articles": [], "confidence": "low", "sources_used": 0}
            }
            yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
            return

        full_answer = ""
        full_think = ""

        for chunk in llm.generate_stream(prompt):
            # chunk 是 dict {"content": "...", "think": "..."}
            content = chunk.get("content", "")
            thinking = chunk.get("thinking", "")

            full_answer += content
            full_think += thinking

            data = {
                "id": "rag-local-001",
                "object": "chat.completion.chunk",
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "content": content,
                            "thinking": thinking  # 新增 think 字段
                        },
                        "finish_reason": None
                    }
                ]
            }
            yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

        # 3️⃣ 最后一帧，拼上引用文章
        if related_articles:
            references_text = "\n\n### 📚 引用文章\n"
            for art in related_articles:
                article_id = art["article_id"]
                online_address = f"https://xz.aliyun.com/news/{article_id}"
                local_address = fr"D:\Project\xianzhishequ\final_xianzhishequ\client\articles\{article_id}\index.md"
                references_text += f"- **{art['title'][0]}**  \n  本地地址: `{local_address}`  \n  [线上地址]({online_address})\n"

            # 把引用作为最后一帧发送
            data = {
                "id": "rag-local-001",
                "object": "chat.completion.chunk",
                "choices": [
                    {
                        "index": 0,
                        "delta": {"content": references_text},
                        "finish_reason": "stop"
                    }
                ],
                "metadata": {
                    "related_articles": related_articles,
                    "confidence": confidence,
                    "sources_used": sources_used
                }
            }
            yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
        else:
            # 如果没有引用文章，也发 stop
            data = {
                "id": "rag-local-001",
                "object": "chat.completion.chunk",
                "choices": [
                    {
                        "index": 0,
                        "delta": {},
                        "finish_reason": "stop"
                    }
                ],
                "metadata": {"related_articles": [], "confidence": confidence, "sources_used": sources_used}
            }
            yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

        # 4️⃣ 结束标志
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream"
    )

def chat_completions_non_stream(req: ChatRequest) -> Dict[str, Any]:
    user_msg = req.messages[-1].content
    rag_result = rag_query(user_msg)

    answer_text = rag_result["answer"]
    related_articles = rag_result.get("related_articles", [])

    if related_articles:
        answer_text += "\n\n### 📚 引用文章\n"
        for art in related_articles:
            article_id = art["article_id"]
            online_address = f"https://xz.aliyun.com/news/{article_id}"
            local_address = fr"D:\Project\xianzhishequ\final_xianzhishequ\client\articles\{article_id}\index.md"
            answer_text += (
                f"- **{art['title'][0]}**  \n"
                f"  本地地址: `{local_address}`  \n"
                f"  [线上地址]({online_address})\n"
            )

    return {
        "id": "rag-local-001",
        "object": "chat.completion",
        "model": req.model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": answer_text
                },
                "finish_reason": "stop",
                "metadata": {
                    "related_articles": related_articles,
                    "confidence": rag_result.get("confidence", "low"),
                    "sources_used": rag_result.get("sources_used", 0)
                }
            }
        ]
    }


@app.get("/models")
def list_models():
    return {
        "object": "list",
        "data": [
            {
                "id": "rag-local",
                "object": "model",
                "owned_by": "local"
            }
        ]
    }
