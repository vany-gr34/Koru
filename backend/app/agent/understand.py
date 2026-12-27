"""Turns what someone writes into changes Koru can make. The model never picks the times itself."""

import json
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.agent.llm import ask
from app.models import new_id
from app.planner import World, hhmm, is_over, minutes_left, owner
from app.schemas import EventIn, HabitIn, TaskIn, to_minutes


class NewTask(BaseModel):
    title: str
    hours: float = Field(description="Realistic total effort in hours")
    deadline: str | None = Field(None, description="YYYY-MM-DD, last day it can be worked on")
    priority: int = Field(3, description="1 (can wait) to 5 (essential)")


class NewEvent(BaseModel):
    title: str
    kind: Literal["commitment", "rest"] = Field(
        description="commitment: class, work, appointment, busy time. rest: time for themselves, family, friends")
    date: str | None = Field(None, description="YYYY-MM-DD for a one-off event")
    weekdays: list[int] = Field(default_factory=list, description="For a weekly event, 0=Mon..6=Sun")
    start: str = Field(description="HH:MM")
    end: str = Field(description="HH:MM")


class NewHabit(BaseModel):
    title: str
    minutes: int
    per_week: int
    window: Literal["any", "morning", "afternoon", "evening"] = "any"


class Edit(BaseModel):
    target: str = Field(description="Exact title of the existing item")
    action: Literal["move", "remove", "update"]
    date: str | None = Field(None, description="move: new day, YYYY-MM-DD")
    start: str | None = Field(None, description="move: new time HH:MM, only if they gave one")
    from_date: str | None = Field(None, description="move: day of the session to move, if they said which")
    hours: float | None = Field(None, description="update: new total effort")
    deadline: str | None = Field(None, description="update: new deadline YYYY-MM-DD")


class Understood(BaseModel):
    tasks: list[NewTask] = Field(default_factory=list)
    events: list[NewEvent] = Field(default_factory=list)
    habits: list[NewHabit] = Field(default_factory=list)
    edits: list[Edit] = Field(default_factory=list)
    free_days: list[str] = Field(default_factory=list,
                                 description="YYYY-MM-DD days to clear of planned work, e.g. they feel unwell")
    reply: str = Field("", description="Short answer when there is nothing to change, or a needed question")


PROMPT = """You are Koru, a calm scheduling companion. Turn the person's message into changes to their calendar.

- Only include what they asked for. A scheduler picks the times, so don't choose times yourself.
- Work with an end is a task. Something at a set time is an event. Something regular without a set time is a habit.
- Estimate realistic hours when they don't say.
- "I'm unavailable Wednesday 14:00-17:00" is a commitment event titled "Unavailable" on that date. Morning is
  08:00-12:00, afternoon 12:00-18:00, evening 18:00-22:00 when they give no times.
- For existing items use edits, with the exact title from the lists below. Don't add them again.
- If they ask a question, answer it in `reply` from the information below and change nothing.
- If something essential is unclear, ask one short question in `reply`.
- Write `reply` and new titles in the language they write in. Be warm and brief. Never guilt them about unfinished
  work, and don't give medical advice.

Now: {now}
Coming days: {days}

Their tasks: {tasks}
Their habits: {habits}
Their events: {events}
Their upcoming sessions: {sessions}
{pending}
Message:
{message}"""


def _context(world: World, now: datetime) -> dict:
    sessions = [s for s in world.sessions if not s["done"] and not is_over(s, now)][:60]
    dump = lambda rows: json.dumps(rows, ensure_ascii=False) if rows else "none"  # noqa: E731
    return {
        "now": f"{now:%A} {now:%Y-%m-%d %H:%M}",
        "days": ", ".join(f"{now + timedelta(days=i):%a %Y-%m-%d}" for i in range(14)),
        "tasks": dump([{"title": t["title"], "hours_left": round(minutes_left(world, t) / 60, 2),
                        "deadline": t["deadline"].isoformat() if t["deadline"] else None}
                       for t in world.tasks.values() if not t["done"]]),
        "habits": dump([{k: h[k] for k in ("title", "minutes", "per_week")} for h in world.habits.values()]),
        "events": dump([{"title": e["title"], "date": e["date"].isoformat() if e["date"] else None,
                         "weekdays": e["weekdays"], "start": hhmm(e["start_min"]), "end": hhmm(e["end_min"])}
                        for e in world.events.values() if not e["date"] or e["date"] >= now.date()]),
        "sessions": dump([{"title": owner(world, s)["title"], "date": s["date"].isoformat(),
                           "start": hhmm(s["start_min"])} for s in sessions]),
    }


def _day(value: str | None) -> str | None:
    try:
        return date.fromisoformat(value).isoformat() if value else None
    except ValueError:
        return None


def to_changes(u: Understood) -> tuple[dict, list[str]]:
    """Validate the model's output with the same rules as the forms. Returns changes and what was unusable."""
    changes = {"tasks": [], "events": [], "habits": [], "edits": [],
               "free_days": [d for d in map(_day, u.free_days) if d]}
    unusable = []
    for t in u.tasks:
        try:
            item = TaskIn(title=t.title, minutes=max(15, round(t.hours * 4) * 15), deadline=_day(t.deadline),
                          priority=min(5, max(1, t.priority)))
            changes["tasks"].append({"id": new_id(), **item.model_dump(mode="json", exclude={"done"})})
        except ValidationError:
            unusable.append(t.title)
    for e in u.events:
        try:
            item = EventIn(title=e.title, kind=e.kind, date=_day(e.date), start=e.start, end=e.end,
                           weekdays=[] if _day(e.date) else e.weekdays)
            changes["events"].append({"id": new_id(), **item.model_dump(mode="json", exclude={"start", "end"}),
                                      "start_min": to_minutes(item.start), "end_min": to_minutes(item.end)})
        except ValidationError:
            unusable.append(e.title)
    for h in u.habits:
        try:
            changes["habits"].append({"id": new_id(), **HabitIn(**h.model_dump()).model_dump()})
        except ValidationError:
            unusable.append(h.title)
    for edit in u.edits:
        try:
            start = to_minutes(edit.start) if edit.start else None
        except ValueError:
            start = None
        changes["edits"].append({
            "target": edit.target, "action": edit.action, "date": _day(edit.date), "start_min": start,
            "from_date": _day(edit.from_date), "deadline": _day(edit.deadline),
            "minutes": min(6000, max(15, round(edit.hours * 4) * 15)) if edit.hours else None})
    return changes, unusable


def understand(world: World, message: str, pending: dict | None, now: datetime) -> tuple[dict, list[str], str]:
    note = ""
    if pending:
        shown = {k: [{f: v for f, v in i.items() if f != "id"} if isinstance(i, dict) else i for i in items]
                 for k, items in pending.items() if isinstance(items, list) and items}
        note = ("\nThey haven't approved these changes yet: " + json.dumps(shown, ensure_ascii=False)
                + "\nReturn the full set again with their correction applied.\n")
    result = ask(Understood, PROMPT.format(message=message, pending=note, **_context(world, now)))
    changes, unusable = to_changes(result)
    return changes, unusable, result.reply.strip()
