"""The agent: understand -> propose -> ask -> commit.

One conversation per person. `ask` pauses the graph with interrupt() until they approve or
dismiss the draft; a new message while a draft is waiting revises it.
Planning and replanning are the same path, because the calendar in the database is the truth.
"""

import logging
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app import planner
from app.agent.llm import LLMUnavailable
from app.agent.understand import understand as read_message
from app.db import SessionLocal
from app.models import Account

log = logging.getLogger("koru")


class State(TypedDict, total=False):
    account_id: str
    message: str | None  # None: "plan my time" without the language model
    reshuffle: bool
    postpone: dict[str, str]
    changes: dict
    proposal: dict | None
    reply: str
    failed: bool


def has_changes(changes: dict | None) -> bool:
    return any((changes or {}).values())


def understand(state: State) -> Command:
    waiting = state.get("proposal")
    with SessionLocal() as db:
        account = db.get(Account, state["account_id"])
        world, now = planner.load(db, account), planner.local_now(account)
    try:
        changes, unusable, reply = read_message(world, state["message"], state.get("changes") if waiting else None, now)
    except LLMUnavailable as error:
        log.warning("Language model unavailable: %s", error)
        return Command(goto="ask" if waiting else END, update={
            "failed": True, "reply": "I can't read messages right now. You can still add things yourself and "
                                     "press “Plan my time”." + (" Your draft is still here." if waiting else "")})
    if not has_changes(changes):
        if unusable:
            reply = f"I need a clearer day or time for: {', '.join(unusable)}."
        return Command(goto="ask" if waiting else END,
                       update={"reply": reply or "I didn't catch anything to change. Could you say it another way?"})
    note = f"I couldn't use: {', '.join(unusable)}. " if unusable else ""
    old = (state.get("changes") or {}).get("postpone") if waiting else None
    return Command(goto="propose", update={"changes": {**changes, "postpone": old or {}}, "reply": note})


def propose(state: State) -> Command:
    changes = dict(state.get("changes") or {}) if state.get("proposal") or state["message"] else {}
    changes["postpone"] = {**changes.get("postpone", {}), **state.get("postpone", {})}
    with SessionLocal() as db:
        account = db.get(Account, state["account_id"])
        proposal = planner.propose(planner.load(db, account), changes, planner.local_now(account),
                                   reshuffle=state.get("reshuffle", False))
    reply = state.get("reply", "") + proposal["message"]
    if proposal["empty"]:
        return Command(goto=END, update={"proposal": None, "changes": {}, "reply": reply})
    return Command(goto="ask", update={"proposal": proposal, "changes": changes, "reply": reply})


def ask(state: State) -> Command:
    if interrupt("draft") == "approve":
        return Command(goto="commit")
    return Command(goto=END, update={"proposal": None, "changes": {}, "failed": False,
                                     "reply": "Okay, nothing changed."})


def commit(state: State) -> Command:
    with SessionLocal() as db:
        account = db.get(Account, state["account_id"], with_for_update=True)
        try:
            planner.commit(db, account, state["proposal"], planner.local_now(account))
        except planner.Stale:
            return Command(goto="propose", update={
                "postpone": {}, "reply": "Your calendar moved on since this draft, so I've refreshed it. "})
        db.commit()
    return Command(goto=END, update={"proposal": None, "changes": {}, "failed": False,
                                     "reply": "Done. It's on your calendar."})


def build_graph(checkpointer):
    g = StateGraph(State)
    g.add_node("understand", understand, destinations=("propose", "ask", END))
    g.add_node("propose", propose, destinations=("ask", END))
    g.add_node("ask", ask, destinations=("commit", END))
    g.add_node("commit", commit, destinations=("propose", END))
    g.add_conditional_edges(START, lambda s: "understand" if s["message"] else "propose", ["understand", "propose"])
    return g.compile(checkpointer=checkpointer)
