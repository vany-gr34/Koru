import asyncio
from collections import defaultdict

from fastapi import APIRouter, HTTPException, Request
from langgraph.types import Command

from app.auth import Me
from app.schemas import AgentReply, AnswerIn, ChatIn, PlanIn

router = APIRouter(tags=["agent"])
_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)  # one step at a time per person


def _config(me) -> dict:
    return {"configurable": {"thread_id": me.id}}


def _reply(values: dict) -> AgentReply:
    return AgentReply(message=values.get("reply", ""), draft=values.get("proposal"),
                      failed=values.get("failed", False))


async def _run(request: Request, me, step) -> AgentReply:
    async with _locks[me.id]:
        return _reply(await request.app.state.graph.ainvoke(step, _config(me)))


def _fresh(me, **values) -> dict:
    return {"account_id": me.id, "message": None, "reshuffle": False, "postpone": {}, "reply": "",
            "failed": False, **values}


@router.get("/draft", response_model=AgentReply)
async def draft(request: Request, me: Me):
    """The draft waiting for an answer, if any, so the app can pick up where it left off."""
    values = (await request.app.state.graph.aget_state(_config(me))).values
    return _reply(values) if values.get("proposal") else AgentReply(message="")


@router.post("/chat", response_model=AgentReply)
async def chat(body: ChatIn, request: Request, me: Me):
    return await _run(request, me, _fresh(me, message=body.message))


@router.post("/plan", response_model=AgentReply)
async def plan(body: PlanIn, request: Request, me: Me):
    """Find time for everything that has none. Works without the language model."""
    return await _run(request, me, _fresh(me, reshuffle=body.reshuffle, postpone={
        k: v.isoformat() for k, v in body.postpone.items()}))


@router.post("/draft/answer", response_model=AgentReply)
async def answer(body: AnswerIn, request: Request, me: Me):
    async with _locks[me.id]:
        graph = request.app.state.graph
        snapshot = await graph.aget_state(_config(me))
        if not any(t.interrupts for t in snapshot.tasks):
            raise HTTPException(409, "There is no draft waiting.")
        return _reply(await graph.ainvoke(
            Command(resume="approve" if body.approve else "dismiss"), _config(me)))
