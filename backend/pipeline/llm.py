"""大模型客户端：兼容任何 OpenAI 接口（默认 DeepSeek）。

特性：
  - 异步 + 信号量并发，逐段总结时提速；
  - 支持 JSON 模式（response_format=json_object），用于生成结构化卡片；
  - MOCK 模式：未配置 API Key 或设置 MOCK_LLM=1 时，返回确定性占位结果，
    方便无密钥演示与自动化测试（简历评审无需 key 也能看完整效果）。
"""
import asyncio
import json
import os
import re

import httpx

from ..config import settings


class LLMClient:
    def __init__(self):
        self.base_url = settings.LLM_BASE_URL.rstrip("/")
        self.api_key = settings.LLM_API_KEY
        self.model = settings.LLM_MODEL
        self.concurrency = max(1, settings.LLM_CONCURRENCY)
        self._sem = asyncio.Semaphore(self.concurrency)
        # 无 key 或显式开启 -> MOCK
        self.mock = (not self.api_key) or os.getenv("MOCK_LLM", "0") == "1"

    async def chat(
        self, messages: list, json_mode: bool = False, temperature: float = 0.3
    ) -> str:
        if self.mock:
            return self._mock_chat(messages, json_mode)
        async with self._sem, httpx.AsyncClient(timeout=120.0) as client:
            payload = {
                "model": self.model,
                "messages": messages,
                "temperature": temperature,
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]

    # ---------------- MOCK ----------------
    def _mock_chat(self, messages: list, json_mode: bool) -> str:
        text = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                text = m.get("content", "")
                break
        if json_mode:
            return json.dumps(
                {
                    "overview": "（演示模式）未配置大模型 API Key，以下为占位结构。",
                    "key_points": ["配置 LLM_API_KEY 后可获得真实要点"],
                    "timeline": [],
                    "highlights": [],
                    "questions": [],
                    "suggestions": "请填入 DeepSeek / OpenAI 等 OpenAI 兼容接口的 API Key。",
                },
                ensure_ascii=False,
            )
        # 段落总结：取前几句作为要点
        body = re.sub(r"^[\s\S]*?字幕片段[:：]\s*", "", text)
        sentences = [s.strip() for s in re.split(r"[。！？!?]", body) if s.strip()][:3]
        if not sentences:
            sentences = [body.strip()[:60]]
        return "\n".join(f"• {s[:60]}" for s in sentences)
