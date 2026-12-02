from typing import Protocol

from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI


class LanguageModel(Protocol):
    async def ainvoke(self, messages: list) -> AIMessage: ...


def create_model(settings, tools, *, http_async_client=None) -> LanguageModel:
    if not settings.llm_api_key:
        raise RuntimeError("LLM_API_KEY is required")
    options = {}
    if settings.llm_reasoning_effort is not None:
        options["reasoning_effort"] = settings.llm_reasoning_effort
    if settings.llm_temperature is not None:
        options["temperature"] = settings.llm_temperature
    return ChatOpenAI(
        model=settings.llm_model, base_url=settings.llm_base_url,
        api_key=settings.llm_api_key, timeout=settings.llm_timeout, max_retries=0,
        http_async_client=http_async_client,
        **options,
    ).bind_tools(tools, parallel_tool_calls=False, strict=True)
