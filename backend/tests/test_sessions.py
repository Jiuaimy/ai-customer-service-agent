import asyncio
from dataclasses import replace
from threading import get_ident

import httpx
import pytest
from langchain_core.messages import ToolMessage
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agent import build_graph
from app.core import Settings
from app.database import Conversation
from app.orders import OrderRepository
from test_agent import MockLLM, headers, send, setup


def snapshot(app):
    with app.state.sessions() as db:
        return [(row.id, row.version, row.messages) for row in
                db.scalars(select(Conversation).order_by(Conversation.id))]


def test_settings_repr_hides_credentials():
    settings = Settings(database_url="sqlite://", jwt_secret="private-signing-key",
                        llm_api_key="private-model-credential")
    assert "private-signing-key" not in repr(settings)
    assert "private-model-credential" not in repr(settings)


def test_sessions_close_before_each_model_call(setup, monkeypatch):
    _, app, _, _ = setup
    first = send(setup, "ORD001").json()
    sessions, tool_sessions, model_threads = [], [], []

    class ThreadOwnedSession(Session):
        def __init__(self, *args, **kwargs):
            self.owner_thread = get_ident()
            self.closed = False
            super().__init__(*args, **kwargs)
            sessions.append(self)

        def get(self, *args, **kwargs):
            assert self.owner_thread == get_ident()
            assert not self.closed
            return super().get(*args, **kwargs)

        def execute(self, *args, **kwargs):
            assert self.owner_thread == get_ident()
            assert not self.closed
            return super().execute(*args, **kwargs)

        def close(self):
            assert self.owner_thread == get_ident()
            super().close()
            self.closed = True

    original_find = OrderRepository.find

    def record_tool_session(repository, order_id):
        tool_sessions.append(repository.db)
        return original_find(repository, order_id)

    monkeypatch.setattr(OrderRepository, "find", record_tool_session)
    app.state.sessions = sessionmaker(app.state.engine, class_=ThreadOwnedSession)

    class ObservingModel(MockLLM):
        async def ainvoke(self, messages):
            model_threads.append(get_ident())
            assert all(session.closed for session in sessions)
            assert app.state.engine.pool.checkedout() == 0
            await asyncio.sleep(0.01)
            assert all(session.closed for session in sessions)
            return await super().ainvoke(messages)

    app.state.graph = build_graph(ObservingModel())
    response = send(setup, "ORD001", conversation_id=first["conversation_id"])
    assert response.status_code == 200
    assert len(model_threads) == 2
    assert len(tool_sessions) == 1
    assert tool_sessions[0].owner_thread != model_threads[0]
    assert all(session.closed for session in sessions)
    assert snapshot(app)[0][1] == 2


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("failure", ["intent_error", "answer_error", "timeout", "denied", "tool_error"])
def test_failed_requests_never_change_history(setup, monkeypatch, existing, failure):
    _, app, _, _ = setup
    conversation = send(setup, "ORD001").json()["conversation_id"] if existing else None
    before = snapshot(app)

    class FailingModel(MockLLM):
        async def ainvoke(self, messages):
            if failure == "intent_error":
                raise RuntimeError("model failed before tools")
            if isinstance(messages[-1], ToolMessage):
                if failure == "answer_error":
                    raise RuntimeError("model failed after tools")
                if failure == "timeout":
                    await asyncio.sleep(1)
            return await super().ainvoke(messages)

    if failure == "tool_error":
        def broken_tool(*args):
            raise RuntimeError("order read failed")
        monkeypatch.setattr(OrderRepository, "find", broken_tool)
    app.state.graph = build_graph(FailingModel())
    response = send(setup, "ORD002" if failure == "denied" else "ORD001",
                    conversation_id=conversation)
    assert response.status_code == {"timeout": 504, "denied": 403}.get(failure, 502)
    assert snapshot(app) == before
    assert app.state.engine.pool.checkedout() == 0


def test_concurrent_turns_preserve_optimistic_lock(setup):
    _, app, _, settings = setup
    cid = send(setup, "ORD001").json()["conversation_id"]
    app.state.settings = replace(settings, agent_timeout=5)

    class ConcurrentModel(MockLLM):
        def __init__(self):
            super().__init__()
            self.arrived = 0
            self.both_read = asyncio.Event()

        async def ainvoke(self, messages):
            self.arrived += 1
            if self.arrived == 2:
                self.both_read.set()
            await asyncio.wait_for(self.both_read.wait(), 2)
            return await super().ainvoke(messages)

    async def run():
        app.state.graph = build_graph(ConcurrentModel())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await asyncio.gather(*[
                client.post("/api/v1/chat", headers=headers(settings),
                            json={"message": text, "conversation_id": cid})
                for text in ("first turn", "second turn")
            ])

    responses = asyncio.run(run())
    assert sorted(response.status_code for response in responses) == [200, 409]
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json()["detail"]["code"] == "CONVERSATION_CONFLICT"
    rows = snapshot(app)
    assert len(rows) == 1
    assert rows[0][1] == 2
    assert len([message for message in rows[0][2] if message["type"] == "human"]) == 2
