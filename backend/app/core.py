import os
from dataclasses import dataclass, field

from fastapi import HTTPException


def fail(status: int, code: str) -> None:
    raise HTTPException(status, detail={"code": code})


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str = field(repr=False)
    llm_model: str = "gpt-4.1-mini"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = field(default="", repr=False)
    llm_reasoning_effort: str | None = None
    llm_temperature: float | None = None
    llm_timeout: float = 15
    agent_timeout: float = 40
    secure_cookie: bool = True

    @classmethod
    def from_env(cls):
        secret = os.environ.get("JWT_SECRET", "")
        if len(secret) < 32:
            raise RuntimeError("JWT_SECRET must contain at least 32 characters")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            jwt_secret=secret,
            llm_model=os.environ.get("LLM_MODEL", "gpt-4.1-mini"),
            llm_base_url=os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1"),
            llm_api_key=os.environ.get("LLM_API_KEY", ""),
            llm_reasoning_effort=os.environ.get("LLM_REASONING_EFFORT") or None,
            llm_temperature=float(os.environ["LLM_TEMPERATURE"]) if os.environ.get("LLM_TEMPERATURE") else None,
            llm_timeout=float(os.environ.get("LLM_TIMEOUT_SECONDS", "15")),
            agent_timeout=float(os.environ.get("AGENT_TIMEOUT_SECONDS", "40")),
            secure_cookie=os.environ.get("COOKIE_SECURE", "true").lower() == "true",
        )
