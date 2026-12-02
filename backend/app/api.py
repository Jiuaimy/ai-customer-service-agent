import asyncio
import logging
from uuid import UUID, uuid4
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from langchain_core.messages import HumanMessage, messages_from_dict, messages_to_dict
from openai import APITimeoutError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from .agent import AgentContext, build_graph, get_order
from .auth import Principal, authenticate, issue_token, passwords, DUMMY_HASH
from .core import Settings, fail
from .database import Conversation, User, database, now
from .llm import create_model
from .orders import OrderService

logger = logging.getLogger(__name__)
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Text
    conversation_id: UUID | None = None


def create_app(settings=None, model=None):
    app = FastAPI(title="ai-customer-service-agent", version="0.2.0")
    app.state.settings = settings or Settings.from_env()
    app.state.engine, app.state.sessions = database(app.state.settings.database_url)
    app.state.graph = build_graph(model or create_model(app.state.settings, [get_order]))
    origins = {"http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000", "http://127.0.0.1:8000"}
    app.add_middleware(CORSMiddleware, allow_origins=sorted(origins),
        allow_credentials=True, allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization"])

    @app.middleware("http")
    async def protect_origin(request: Request, call_next):
        if request.method == "POST" and not request.headers.get("authorization"):
            if request.cookies.get("access_token") or request.url.path.endswith("/login"):
                if request.headers.get("origin") not in origins:
                    return JSONResponse(status_code=403, content={"detail": {"code": "ORIGIN_FORBIDDEN"}})
        return await call_next(request)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        logger.error("database_failure type=%s", type(exc).__name__)
        return JSONResponse(status_code=503, content={"detail": {"code": "DATABASE_UNAVAILABLE"}})

    @app.get("/api/v1/health")
    def health():
        return {"status": "ok", "service": "ai-customer-service-agent", "version": "0.2.0"}

    @app.post("/api/v1/auth/login")
    def login(body: Login, response: Response):
        with app.state.sessions() as db:
            user = db.get(User, body.username)
            valid = passwords.verify(body.password, user.password_hash if user else DUMMY_HASH)
            if not user or not valid:
                fail(401, "AUTH_INVALID")
            token = issue_token(user.id, app.state.settings)
        response.set_cookie("access_token", token, httponly=True, secure=app.state.settings.secure_cookie,
                            samesite="strict", max_age=1800, path="/")
        return {"access_token": token, "token_type": "bearer"}

    @app.post("/api/v1/auth/logout")
    def logout(response: Response):
        response.delete_cookie("access_token", path="/")
        return {"success": True}

    @app.get("/api/v1/auth/me")
    def me(principal: Principal = Depends(authenticate)):
        return {"username": principal.user_id}

    @app.get("/api/v1/conversations")
    def conversations(principal: Principal = Depends(authenticate)):
        with app.state.sessions() as db:
            rows = db.scalars(select(Conversation).where(Conversation.owner_id == principal.user_id)
                              .order_by(Conversation.updated_at.desc()).limit(50))
            return [{"id": row.id, "updated_at": row.updated_at.isoformat()} for row in rows]

    @app.get("/api/v1/conversations/{conversation_id}")
    def history(conversation_id: UUID, principal: Principal = Depends(authenticate)):
        with app.state.sessions() as db:
            row = db.get(Conversation, str(conversation_id))
            if not row or row.owner_id != principal.user_id:
                fail(403, "CONVERSATION_NOT_ACCESSIBLE")
            messages = messages_from_dict(row.messages)
            return {"id": row.id, "messages": [{"role": m.type, "content": m.content}
                    for m in messages if m.type in {"human", "ai"} and not getattr(m, "tool_calls", [])]}

    @app.post("/api/v1/chat")
    async def chat(body: ChatRequest, principal: Principal = Depends(authenticate)):
        conversation_id = str(body.conversation_id or uuid4())
        version, messages = 0, []
        if body.conversation_id:
            with app.state.sessions() as db:
                row = db.get(Conversation, conversation_id)
                if not row or row.owner_id != principal.user_id:
                    fail(403, "CONVERSATION_NOT_ACCESSIBLE")
                version = row.version
                messages = messages_from_dict(row.messages)

        # Only the thread-safe factory and trusted principal cross into the graph.
        service = OrderService(app.state.sessions, principal)
        try:
            result = await asyncio.wait_for(app.state.graph.ainvoke(
                {"messages": [*messages, HumanMessage(content=body.message)]},
                context=AgentContext(orders=service)), timeout=app.state.settings.agent_timeout)
        except (TimeoutError, APITimeoutError):
            fail(504, "AGENT_TIMEOUT")
        except (SQLAlchemyError, HTTPException):
            raise
        except Exception as exc:
            logger.error("agent_failure type=%s", type(exc).__name__)
            fail(502, "AGENT_UNAVAILABLE")

        saved_messages = messages_to_dict(result["messages"])
        with app.state.sessions.begin() as db:
            if body.conversation_id:
                updated = db.execute(update(Conversation).where(
                    Conversation.id == conversation_id, Conversation.version == version,
                    Conversation.owner_id == principal.user_id,
                ).values(messages=saved_messages, version=version + 1, updated_at=now()))
                if updated.rowcount != 1:
                    fail(409, "CONVERSATION_CONFLICT")
            else:
                db.add(Conversation(id=conversation_id, owner_id=principal.user_id,
                                    messages=saved_messages, version=1))
        logger.info("chat_completed conversation=%s intent=%s", conversation_id, result["intent"])
        return {"conversation_id": conversation_id, "reply": result["messages"][-1].content,
                "order": result.get("tool_result"), "workflow_status": result["workflow_status"]}
    return app
