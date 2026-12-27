"""The heart of Koru: turns what the user has and wants into a draft calendar.

`World` is a plain in-memory copy of one user's data. Changes are applied to the copy, the
scheduler fills in the sessions, and the result is only a draft. `commit` writes it once the
user approves.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as Db

from app.models import Account, Event, Habit, Session, Task, new_id
from app.scheduler import STEP, Chunk, solve, subtract

MAX_DAYS = 42
HABIT_PRIORITY = 2
WINDOWS = {"any": (0, 1440), "morning": (0, 720), "afternoon": (720, 1020), "evening": (1020, 1440)}


def local_now(account: Account) -> datetime:
    return datetime.now(ZoneInfo(account.timezone)).replace(tzinfo=None)


def hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def hours(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return " ".join(p for p in (f"{h} h" if h else "", f"{m} min" if m else "") if p) or "0 min"


def day_name(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b}"


@dataclass
class World:
    account: Account
    tasks: dict[str, dict]
    events: dict[str, dict]
    habits: dict[str, dict]
    sessions: list[dict]


def load(db: Db, account: Account) -> World:
    def rows(model, *fields):
        found = db.scalars(select(model).where(model.account_id == account.id)).all()
        return [{f: getattr(r, f) for f in ("id", *fields)} for r in found]

    return World(
        account=account,
        tasks={t["id"]: t for t in rows(Task, "title", "minutes", "deadline", "priority", "done")},
        events={e["id"]: e for e in rows(Event, "title", "kind", "date", "weekdays", "start_min", "end_min")},
        habits={h["id"]: h for h in rows(Habit, "title", "minutes", "per_week", "window")},
        sessions=sorted(rows(Session, "task_id", "habit_id", "date", "start_min", "minutes", "done",
                             "actual_minutes"), key=lambda s: (s["date"], s["start_min"])),
    )


def events_on(world: World, day: date) -> list[dict]:
    return [e for e in world.events.values()
            if (e["date"] == day if e["date"] else day.weekday() in e["weekdays"])]


def is_future(session: dict, now: datetime) -> bool:
    return (session["date"], session["start_min"]) >= (now.date(), now.hour * 60 + now.minute)


def is_over(session: dict, now: datetime) -> bool:
    return (session["date"], session["start_min"] + session["minutes"]) <= (now.date(), now.hour * 60 + now.minute)


def free_time(world: World, day: date, now: datetime | None = None) -> list[tuple[int, int]]:
    a = world.account
    gaps = [(a.day_start, a.day_end)]
    if now and day == now.date():
        gaps = subtract(gaps, 0, now.hour * 60 + now.minute + 1)
    for e in events_on(world, day):
        gaps = subtract(gaps, e["start_min"], e["end_min"])
    return gaps


def day_limit(world: World, day: date) -> int:
    """Minutes of planned work a day can hold once its commitments are counted."""
    busy = sum(e["end_min"] - e["start_min"] for e in events_on(world, day) if e["kind"] == "commitment")
    return max(0, world.account.max_day_minutes - busy)


def owner(world: World, session: dict) -> dict:
    return world.tasks[session["task_id"]] if session["task_id"] else world.habits[session["habit_id"]]


def minutes_left(world: World, task: dict) -> int:
    if task["done"]:
        return 0
    return max(0, task["minutes"] - sum(
        s["minutes"] for s in world.sessions if s["task_id"] == task["id"] and s["done"]))


def _find(world: World, title: str) -> tuple[str, dict] | None:
    wanted = title.strip().casefold()
    pools = [("task", [t for t in world.tasks.values() if not t["done"]]),
             ("habit", list(world.habits.values())), ("event", list(world.events.values()))]
    items = [(kind, item) for kind, pool in pools for item in pool]
    exact = [i for i in items if i[1]["title"].casefold() == wanted]
    if exact:
        return exact[0]
    close = [i for i in items if wanted in i[1]["title"].casefold() or i[1]["title"].casefold() in wanted]
    return close[0] if len(close) == 1 else None


def _apply(world: World, changes: dict, now: datetime) -> tuple[list[str], list[dict], list[dict], set[date]]:
    """Apply requested changes to the copy.

    Returns what changed (for the user to read), sessions pinned to a time the user asked for,
    sessions those pins replace, and days to keep free.
    """
    today, summary, pinned, released = now.date(), [], [], []

    for t in changes.get("tasks", []):
        deadline = date.fromisoformat(t["deadline"]) if t.get("deadline") else None
        world.tasks[t["id"]] = {**t, "deadline": deadline, "done": False}
        summary.append(f"New task: {t['title']}, {hours(t['minutes'])}"
                       + (f", due {day_name(deadline)}" if deadline else ""))
    for e in changes.get("events", []):
        day = date.fromisoformat(e["date"]) if e.get("date") else None
        world.events[e["id"]] = {**e, "date": day}
        when = day_name(day) if day else ", ".join(
            ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][d] for d in e["weekdays"])
        label = "Protected time" if e["kind"] == "rest" else "Commitment"
        summary.append(f"{label}: {e['title']}, {when} {hhmm(e['start_min'])}–{hhmm(e['end_min'])}")
    for h in changes.get("habits", []):
        world.habits[h["id"]] = dict(h)
        summary.append(f"New habit: {h['title']}, {hours(h['minutes'])}, {h['per_week']}× a week")
    for task_id, day in changes.get("postpone", {}).items():
        if task_id in world.tasks:
            world.tasks[task_id]["deadline"] = date.fromisoformat(day)
            summary.append(f"{world.tasks[task_id]['title']} is now due {day_name(date.fromisoformat(day))}")

    for edit in changes.get("edits", []):
        found = _find(world, edit["target"])
        if not found:
            summary.append(f"I couldn't tell which item “{edit['target']}” is, so I left it alone")
            continue
        kind, item = found
        title = item["title"]
        if edit["action"] == "remove":
            {"task": world.tasks, "habit": world.habits, "event": world.events}[kind].pop(item["id"])
            world.sessions = [s for s in world.sessions if item["id"] not in (s["task_id"], s["habit_id"])]
            summary.append(f"Remove: {title}")
        elif edit["action"] == "update":
            if kind == "task" and edit.get("minutes"):
                item["minutes"] = edit["minutes"]
                summary.append(f"{title} now needs {hours(item['minutes'])}")
            if kind == "task" and edit.get("deadline"):
                item["deadline"] = date.fromisoformat(edit["deadline"])
                summary.append(f"{title} is now due {day_name(item['deadline'])}")
        elif edit["action"] == "move" and edit.get("date"):
            day, start = date.fromisoformat(edit["date"]), edit.get("start_min")
            if day < today:
                summary.append(f"{day_name(day)} has already passed, so {title} stays where it is")
            elif kind == "event":
                if not item["date"]:
                    summary.append(f"{title} repeats every week. You can change its times under Routines")
                    continue
                length = item["end_min"] - item["start_min"]
                start = item["start_min"] if start is None else min(start, 1440 - length)
                item.update(date=day, start_min=start, end_min=start + length)
                summary.append(f"{title} moves to {day_name(day)} {hhmm(start)}")
            else:
                _move(world, item, title, day, start, edit.get("from_date"), now, summary, pinned, released)
    free_days = {date.fromisoformat(d) for d in changes.get("free_days", [])}
    summary += [f"Keep {day_name(d)} free of planned work" for d in sorted(free_days) if d >= today]
    return summary, pinned, released, free_days


def _move(world, item, title, day, start, from_date, now, summary, pinned, released):
    upcoming = [s for s in world.sessions if item["id"] in (s["task_id"], s["habit_id"])
                and not s["done"] and is_future(s, now) and s not in released
                and (not from_date or s["date"].isoformat() == from_date)]
    if not upcoming:
        summary.append(f"{title} has no upcoming session to move")
        return
    session = upcoming[0]
    size, gaps = session["minutes"], free_time(world, day, now)
    for p in pinned:
        if p["date"] == day:
            gaps = subtract(gaps, p["start_min"], p["start_min"] + p["minutes"])
    if start is not None and not any(a <= start and start + size <= b for a, b in gaps):
        summary.append(f"{hhmm(start)} on {day_name(day)} isn't free, so I looked for another time that day")
        start = None
    if start is None:
        for other in world.sessions:
            if other is not session and other["date"] == day and not other["done"]:
                pause = world.account.break_minutes
                gaps = subtract(gaps, other["start_min"] - pause, other["start_min"] + other["minutes"] + pause)
        starts = [-(-a // STEP) * STEP for a, b in gaps if -(-a // STEP) * STEP + size <= b]
        if not starts:
            summary.append(f"There's no room for {title} on {day_name(day)}, so it stays where it is")
            return
        start = starts[0]
    released.append(session)
    pinned.append({**session, "date": day, "start_min": start})
    if session["task_id"] and item["deadline"] and item["deadline"] < day:
        item["deadline"] = day
    summary.append(f"{title} moves to {day_name(day)} {hhmm(start)}")


def propose(world: World, changes: dict, now: datetime, reshuffle: bool = False) -> dict:
    """Build a draft. Sessions that still work stay where they are."""
    account, today = world.account, now.date()
    version = account.version
    before = {s["id"]: dict(s) for s in world.sessions}
    summary, pinned, released, free_days = _apply(world, changes, now)

    habit_end = today + timedelta(days=13 - today.weekday())  # Sunday of next week
    open_tasks = [t for t in world.tasks.values() if not t["done"]]
    last = max([habit_end] + [t["deadline"] for t in open_tasks if t["deadline"]])
    last = min(last, today + timedelta(days=MAX_DAYS - 1))
    days = [today + timedelta(days=i) for i in range((last - today).days + 1)]
    index = {d: i for i, d in enumerate(days)}
    free = [free_time(world, d, now) for d in days]
    caps = [0 if d in free_days else day_limit(world, d) for d in days]
    pause = account.break_minutes

    # 1. Keep every upcoming session that is still valid.
    kept = list(pinned)
    for s in world.sessions:
        if s["done"] or is_over(s, now) or s in released:
            continue
        if not is_future(s, now):
            kept.append(s)  # happening right now
            continue
        if reshuffle:
            continue
        end, own = s["start_min"] + s["minutes"], owner(world, s)
        clashes = any(p["date"] == s["date"] and s["start_min"] < p["start_min"] + p["minutes"]
                      and p["start_min"] < end for p in pinned)
        late = s["task_id"] and (own["done"] or own["deadline"] and s["date"] > own["deadline"])
        fits = any(a <= s["start_min"] and end <= b for a, b in free_time(world, s["date"]))
        if not clashes and not late and fits and s["date"] not in free_days:
            kept.append(s)
    kept.sort(key=lambda s: (s["date"], s["start_min"]))

    # 2. Work out what still needs time.
    chunks, needs = [], {}
    for t in sorted(open_tasks, key=lambda t: (t["deadline"] or date.max, -t["priority"])):
        mine = [s for s in kept if s["task_id"] == t["id"]]
        left = minutes_left(world, t) - sum(s["minutes"] for s in mine)
        while mine and left <= -mine[-1]["minutes"]:  # needs less time than planned: free the last ones
            surplus = mine.pop()
            left += surplus["minutes"]
            kept.remove(surplus)
        if left <= 0:
            continue
        needs[t["id"]] = left
        deadline = min(t["deadline"] or last, last)
        while left > 0:
            size = min(left, account.focus_minutes)
            chunks.append(Chunk(t["id"], size, 0, (deadline - today).days, t["priority"]))
            left -= size
    for h in world.habits.values():
        monday = today - timedelta(days=today.weekday())
        for week in (monday, monday + timedelta(days=7)):
            sunday = week + timedelta(days=6)
            count = {s["date"] for s in world.sessions + kept if s["habit_id"] == h["id"]
                     and week <= s["date"] <= sunday and (s["done"] or s in kept)}
            options = [d for d in days if week <= d <= sunday and d not in count and d not in free_days]
            for _ in range(min(h["per_week"] - len(count), len(options))):
                chunks.append(Chunk(f"{h['id']}|{week}", h["minutes"], index[options[0]], index[options[-1]],
                                    HABIT_PRIORITY, WINDOWS[h["window"]], {index[d] for d in count if d in index},
                                    one_per_day=True))

    for s in kept + [s for s in world.sessions if s["done"]]:
        i = index.get(s["date"])
        if i is not None:
            caps[i] = max(0, caps[i] - s["minutes"])
            free[i] = subtract(free[i], s["start_min"] - pause, s["start_min"] + s["minutes"] + pause)

    # 3. Place it, and be honest about what doesn't fit.
    placed, missing = [], defaultdict(int)
    for c, spot in zip(chunks, solve(chunks, free, caps, pause)):
        key = c.group.split("|")[0]
        if spot is None:
            missing[key] += c.minutes
            continue
        is_task = key in world.tasks
        placed.append({"id": new_id(), "task_id": key if is_task else None, "habit_id": None if is_task else key,
                       "date": days[spot[0]], "start_min": spot[1], "minutes": c.minutes})

    staying = {s["id"] for s in kept}
    dropped = [s for s in before.values() if not s["done"] and not is_over(s, now) and s["id"] not in staying]
    replaced = {s["task_id"] or s["habit_id"] for s in dropped}
    out = []
    for s in kept:
        moved = (before[s["id"]]["date"], before[s["id"]]["start_min"]) != (s["date"], s["start_min"])
        out.append((s, "moved" if moved else "kept"))
    out += [(s, "moved" if (s["task_id"] or s["habit_id"]) in replaced else "new") for s in placed]
    out.sort(key=lambda p: (p[0]["date"], p[0]["start_min"]))

    unfit = [{"id": k, "title": (world.tasks.get(k) or world.habits[k])["title"], "minutes": v,
              "kind": "task" if k in world.tasks else "habit",
              "deadline": world.tasks[k]["deadline"].isoformat()
              if k in world.tasks and world.tasks[k]["deadline"] else None}
             for k, v in missing.items()]
    return {
        "version": version,
        "changes": changes,
        "summary": summary,
        "sessions": [{"id": s["id"], "task_id": s["task_id"], "habit_id": s["habit_id"],
                      "title": owner(world, s)["title"], "date": s["date"].isoformat(),
                      "start": hhmm(s["start_min"]), "end": hhmm(s["start_min"] + s["minutes"]),
                      "change": change} for s, change in out],
        "events": [{"id": e["id"], "title": e["title"], "kind": e["kind"], "date": d.isoformat(),
                    "start": hhmm(e["start_min"]), "end": hhmm(e["end_min"])}
                   for d in days for e in events_on(world, d)
                   if e["id"] in {x["id"] for x in changes.get("events", [])}],
        "dropped": [s["id"] for s in dropped],
        "unfit": unfit,
        "message": _message(world, unfit, placed, pinned, summary, dropped, now, days),
        "empty": not (summary or placed or dropped or unfit),
    }


def _message(world, unfit, placed, pinned, summary, dropped, now, days) -> str:
    tasks = [u for u in unfit if u["kind"] == "task"]
    if tasks:
        until = min(date.fromisoformat(max(u["deadline"] or days[-1].isoformat() for u in tasks)), days[-1])
        span = [d for d in days if d <= until]
        need = sum(minutes_left(world, t) for t in world.tasks.values()
                   if t["deadline"] is None and until == days[-1] or t["deadline"] and t["deadline"] <= until)
        room = sum(min(day_limit(world, d), sum(b - a for a, b in free_time(world, d, now))) for d in span)
        if until < now.date():
            return "Some of this was due before today. Give it a new date and I'll find room for it."
        if need > room:
            return (f"This is {hours(need)} of work by {day_name(until)}, and you have about {round(room / 60)} h "
                    "without cutting into your rest. What can wait?")
        return "Not everything fits without cutting into your rest or breaks. What can wait?"
    if unfit:
        return "Your work fits. Some habits don't this time, and that's okay."
    if placed or pinned or dropped:
        return "Everything fits, and your rest is protected. Does this look right?"
    if summary:
        return "Here's what will change. Does this look right?"
    return "Everything already has its place. Nothing to change."


class Stale(Exception):
    """The calendar changed, or time passed, since the draft was made."""


def commit(db: Db, account: Account, proposal: dict, now: datetime) -> None:
    """Write an approved draft. `account` must be locked by the caller."""
    planned = [{**s, "day": date.fromisoformat(s["date"]),
                "start_min": int(s["start"][:2]) * 60 + int(s["start"][3:]),
                "end_min": int(s["end"][:2]) * 60 + int(s["end"][3:])} for s in proposal["sessions"]]
    if account.version != proposal["version"] or any(
            s["change"] != "kept" and not is_future({"date": s["day"], "start_min": s["start_min"]}, now)
            for s in planned):
        raise Stale

    world = load(db, account)
    old = {m: set(getattr(world, m)) for m in ("tasks", "events", "habits")}
    _apply(world, proposal["changes"], now)
    db.execute(delete(Session).where(Session.account_id == account.id, Session.id.in_(proposal["dropped"])))
    for name, model in (("tasks", Task), ("events", Event), ("habits", Habit)):
        items = getattr(world, name)
        gone = old[name] - set(items)
        if gone:
            db.execute(delete(model).where(model.account_id == account.id, model.id.in_(gone)))
        for item in items.values():
            if item["id"] in old[name]:
                row = db.get(model, item["id"])
                for field, value in item.items():
                    setattr(row, field, value)
            else:
                db.add(model(account_id=account.id, **item))
    db.flush()
    for s in planned:
        if s["change"] == "kept":
            continue
        row = db.get(Session, s["id"])
        if row is None:
            row = Session(id=s["id"], account_id=account.id, task_id=s["task_id"], habit_id=s["habit_id"])
            db.add(row)
        row.date, row.start_min, row.minutes = s["day"], s["start_min"], s["end_min"] - s["start_min"]
    account.version += 1
