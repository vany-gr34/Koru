"""Tasks, events, habits and sessions."""

from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import delete

from app import planner
from app.auth import DbDep, Me, MeChanging
from app.models import Event, Habit, Session, Task
from app.planner import hhmm, hours
from app.schemas import (CalendarOut, DayLoad, EventIn, EventOut, HabitIn, HabitOut, Notice, Occurrence,
                         SessionOut, SessionPatch, TaskIn, TaskOut, to_minutes)

router = APIRouter()


def _own(db, model, item_id: str, account):
    row = db.get(model, item_id)
    if row is None or row.account_id != account.id:
        raise HTTPException(404, "Not found.")
    return row


def _task_out(world: planner.World, t: dict, now: datetime) -> TaskOut:
    mine = [s for s in world.sessions if s["task_id"] == t["id"]]
    left = planner.minutes_left(world, t)
    planned = sum(s["minutes"] for s in mine if not s["done"] and not planner.is_over(s, now))
    return TaskOut(**t, done_minutes=sum(s["minutes"] for s in mine if s["done"]), planned_minutes=planned,
                   unplanned_minutes=max(0, left - planned))


# ---------- tasks ----------
@router.get("/tasks", response_model=list[TaskOut], tags=["tasks"])
def list_tasks(me: Me, db: DbDep):
    world, now = planner.load(db, me), planner.local_now(me)
    tasks = sorted(world.tasks.values(), key=lambda t: (t["done"], t["deadline"] or date.max, -t["priority"]))
    return [_task_out(world, t, now) for t in tasks]


def _save_task(db, me, row: Task, body: TaskIn) -> TaskOut:
    for field, value in body.model_dump().items():
        setattr(row, field, value)
    db.add(row)
    db.flush()
    now = planner.local_now(me)
    if row.done:  # finished early: give the time back
        for s in planner.load(db, me).sessions:
            if s["task_id"] == row.id and not s["done"] and planner.is_future(s, now):
                db.execute(delete(Session).where(Session.id == s["id"]))
    db.commit()
    world = planner.load(db, me)
    return _task_out(world, world.tasks[row.id], now)


@router.post("/tasks", response_model=TaskOut, status_code=201, tags=["tasks"])
def add_task(body: TaskIn, me: MeChanging, db: DbDep):
    return _save_task(db, me, Task(account_id=me.id), body)


@router.put("/tasks/{item_id}", response_model=TaskOut, tags=["tasks"])
def edit_task(item_id: str, body: TaskIn, me: MeChanging, db: DbDep):
    return _save_task(db, me, _own(db, Task, item_id, me), body)


@router.delete("/tasks/{item_id}", status_code=204, tags=["tasks"])
def delete_task(item_id: str, me: MeChanging, db: DbDep):
    db.delete(_own(db, Task, item_id, me))
    db.commit()


# ---------- events ----------
def _event_out(e: Event) -> EventOut:
    return EventOut(id=e.id, title=e.title, kind=e.kind, date=e.date, weekdays=e.weekdays,
                    start=hhmm(e.start_min), end=hhmm(e.end_min))


def _save_event(db, row: Event, body: EventIn) -> EventOut:
    row.title, row.kind, row.date, row.weekdays = body.title, body.kind, body.date, body.weekdays
    row.start_min, row.end_min = to_minutes(body.start), to_minutes(body.end)
    db.add(row)
    db.commit()
    return _event_out(row)


@router.get("/events", response_model=list[EventOut], tags=["events"])
def list_events(me: Me, db: DbDep):
    rows = planner.load(db, me).events.values()
    return [_event_out(Event(**e)) for e in
            sorted(rows, key=lambda e: (e["date"] or date.min, e["start_min"], e["title"]))]


@router.post("/events", response_model=EventOut, status_code=201, tags=["events"])
def add_event(body: EventIn, me: MeChanging, db: DbDep):
    return _save_event(db, Event(account_id=me.id), body)


@router.put("/events/{item_id}", response_model=EventOut, tags=["events"])
def edit_event(item_id: str, body: EventIn, me: MeChanging, db: DbDep):
    return _save_event(db, _own(db, Event, item_id, me), body)


@router.delete("/events/{item_id}", status_code=204, tags=["events"])
def delete_event(item_id: str, me: MeChanging, db: DbDep):
    db.delete(_own(db, Event, item_id, me))
    db.commit()


# ---------- habits ----------
@router.get("/habits", response_model=list[HabitOut], tags=["habits"])
def list_habits(me: Me, db: DbDep):
    return sorted(planner.load(db, me).habits.values(), key=lambda h: h["title"].casefold())


def _save_habit(db, row: Habit, body: HabitIn) -> Habit:
    for field, value in body.model_dump().items():
        setattr(row, field, value)
    db.add(row)
    db.commit()
    return row


@router.post("/habits", response_model=HabitOut, status_code=201, tags=["habits"])
def add_habit(body: HabitIn, me: MeChanging, db: DbDep):
    return _save_habit(db, Habit(account_id=me.id), body)


@router.put("/habits/{item_id}", response_model=HabitOut, tags=["habits"])
def edit_habit(item_id: str, body: HabitIn, me: MeChanging, db: DbDep):
    return _save_habit(db, _own(db, Habit, item_id, me), body)


@router.delete("/habits/{item_id}", status_code=204, tags=["habits"])
def delete_habit(item_id: str, me: MeChanging, db: DbDep):
    db.delete(_own(db, Habit, item_id, me))
    db.commit()


# ---------- calendar ----------
def _session_out(world: planner.World, s: dict, now: datetime) -> SessionOut:
    return SessionOut(id=s["id"], task_id=s["task_id"], habit_id=s["habit_id"],
                      title=planner.owner(world, s)["title"], date=s["date"], start=hhmm(s["start_min"]),
                      end=hhmm(s["start_min"] + s["minutes"]), done=s["done"],
                      actual_minutes=s["actual_minutes"], missed=not s["done"] and planner.is_over(s, now))


@router.patch("/sessions/{item_id}", response_model=SessionOut, tags=["calendar"])
def mark_session(item_id: str, body: SessionPatch, me: MeChanging, db: DbDep):
    row = _own(db, Session, item_id, me)
    row.done, row.actual_minutes = body.done, body.actual_minutes if body.done else None
    db.commit()
    world = planner.load(db, me)
    return _session_out(world, next(s for s in world.sessions if s["id"] == item_id), planner.local_now(me))


def _load(world: planner.World, day: date) -> DayLoad:
    planned = sum(s["minutes"] for s in world.sessions if s["date"] == day)
    busy = sum(e["end_min"] - e["start_min"] for e in planner.events_on(world, day) if e["kind"] == "commitment")
    limit, total = world.account.max_day_minutes, planned + busy
    level = "over" if total > limit else "full" if total > limit * .65 else "light" if total else "open"
    return DayLoad(date=day, planned_minutes=planned, commitment_minutes=busy, limit_minutes=limit, level=level)


def _notices(world: planner.World, now: datetime) -> list[Notice]:
    out = []
    unplanned = sum(_task_out(world, t, now).unplanned_minutes for t in world.tasks.values())
    slipped = [s for s in world.sessions if s["task_id"] and not s["done"] and planner.is_over(s, now)
               and s["date"] >= now.date() - timedelta(days=2)]
    if unplanned and slipped:
        out.append(Notice(kind="slipped", text=f"Some plans slipped, and that's okay. {hours(unplanned)} "
                                               "of work can find a new time."))
    elif unplanned:
        out.append(Notice(kind="unplanned", text=f"{hours(unplanned)} of work doesn't have a time yet."))
    over = [d for d in (now.date() + timedelta(days=i) for i in range(7)) if _load(world, d).level == "over"]
    if over:
        names = ", ".join(planner.day_name(d) for d in over)
        out.append(Notice(kind="overload", text=f"{names} goes past your daily limit. Could something wait?"))
    return out


@router.get("/calendar", response_model=CalendarOut, tags=["calendar"])
def calendar(me: Me, db: DbDep, start: date, days: Annotated[int, Query(ge=1, le=42)] = 7):
    world, now = planner.load(db, me), planner.local_now(me)
    span = [start + timedelta(days=i) for i in range(days)]
    return CalendarOut(
        now=now.isoformat(timespec="minutes"),
        sessions=[_session_out(world, s, now) for s in world.sessions if span[0] <= s["date"] <= span[-1]],
        events=[Occurrence(id=e["id"], title=e["title"], kind=e["kind"], date=d, start=hhmm(e["start_min"]),
                           end=hhmm(e["end_min"])) for d in span for e in planner.events_on(world, d)],
        days=[_load(world, d) for d in span],
        notices=_notices(world, now),
    )
