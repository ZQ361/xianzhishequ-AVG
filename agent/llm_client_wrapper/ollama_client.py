import json
from typing import List, Optional

import requests

from agent.config.settings import OLLAMA_URL, OLLAMA_MODEL


# =========================
# LLM 生成 description（你可以替换实现）
# =========================

class OllamaClient:
    def __init__(self, base_url=OLLAMA_URL, default_model=OLLAMA_MODEL):
        self.base_url = base_url
        self.default_model = default_model
        self.conversation_history = []

    def generate(self,
                 prompt: str,
                 model: Optional[str] = None,
                 temperature: float = 0.7,
                 max_tokens: int = 512,
                 think: bool = True,
                 top_p: float = 0.9,
                 repeat_penalty: float = 1.1,
                 ) -> str:
        """生成文本"""
        model = model or self.default_model

        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "think": think,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "top_p": top_p,
                "repeat_penalty": repeat_penalty
            }
        }

        response = requests.post(f"{self.base_url}/api/generate", json=payload)
        return response.json()["response"]

    def generate_stream(self, prompt: str, model: Optional[str] = None, **options):
        """
        流式生成文本，同时返回 think 信息
        每个 yield 返回 dict: {"content": "...", "think": "..."}
        """
        payload = {
            "model": model or self.default_model,
            "prompt": prompt,
            "stream": True,
            "think": True,
            "options": options
        }

        with requests.post(f"{self.base_url}/api/generate", json=payload, stream=True) as response:
            for line in response.iter_lines():
                if not line:
                    continue
                data = json.loads(line.decode("utf-8"))
                # 每次都返回 content 和 think
                chunk = {
                    "content": data.get("response", ""),
                    "thinking": data.get("thinking", "")
                }
                yield chunk

                if data.get("done"):
                    break

    def chat(self,
             user_input: str,
             system_prompt: Optional[str] = None,
             model: Optional[str] = None) -> str:
        """对话模式（保持上下文）"""
        model = model or self.default_model

        # 添加用户输入到历史
        self.conversation_history.append({"role": "user", "content": user_input})

        # 构建消息列表
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.extend(self.conversation_history[-10:])  # 只保留最近10轮

        response = requests.post(
            f"{self.base_url}/api/chat",
            json={
                "model": model,
                "messages": messages,
                "stream": False
            }
        )

        assistant_response = response.json()["message"]["content"]
        # 添加助手回复到历史
        self.conversation_history.append({"role": "assistant", "content": assistant_response})

        return assistant_response

    def clear_history(self):
        """清空对话历史"""
        self.conversation_history.clear()

    def list_models(self) -> List[str]:
        """列出本地可用的模型"""
        response = requests.get(f"{self.base_url}/api/tags")
        models = [model["name"] for model in response.json().get("models", [])]
        return models