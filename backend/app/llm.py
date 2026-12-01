from typing import Protocol

from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI


class LanguageModel(Protocol):
    async def ainvoke(self, messages: list) -> AIMessage: ...


def create_model(settings, tools, *, http_async_client=None) -> LanguageModel:
    if not settings.llm_api_key:
        raise RuntimeError("LLM_API_KEY is required")
    return ChatOpenAI(
        model=settings.llm_model, base_url=settings.llm_base_url,
        api_key=settings.llm_api_key, timeout=settings.llm_timeout, max_retries=0,
        http_async_client=http_async_client,
    ).bind_tools(tools, parallel_tool_calls=False, strict=True)
