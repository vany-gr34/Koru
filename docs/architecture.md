# How Koru works

```mermaid
flowchart LR
    Web["Web app"] --> API["FastAPI /api"]
    API --> Agent
    subgraph Agent["LangGraph agent"]
        U["understand<br/>(language model)"] --> P["propose"] --> A["ask<br/>(waits for the person)"] --> C["commit"]
        A -. "new message" .-> U
    end
    P --> S["OR-Tools scheduler"]
    C --> DB[("Postgres")]
```

## The main ideas

**The database is the truth.** Tasks, events, habits and sessions live in tables. Planning a new week and fixing a
broken one are the same operation: look at what exists, keep what still works, find room for the rest.

**The language model only reads.** It turns a message into structured changes, checked by the same rules as the
forms. It never picks times. "Plan my time" works without it.

**Everything is a draft first.** A draft remembers the account version it was made from. If anything changed before
approval, or its times have passed, Koru refreshes the draft and asks again.

**Times are local.** A session is a date and minutes since midnight in the person's timezone, so a 09:00 class stays
at 09:00.

## How the scheduler decides

Free time is the person's planning hours minus rest and commitments. The solver only ever sees free time.

- Never: overlaps, missing breaks, work after a deadline, more than the daily limit (commitments count towards it).
- Then, in order: fit the most important work, keep days under about 65% of the limit, finish early.
- Long tasks are split into sessions. If a task only partly fits, Koru plans what it can and says how much is left.
- Habits aim for a number of times a week, once a day at most. Missed ones don't pile up.

It looks ahead to the last deadline, up to 42 days. Habits are planned until the end of next week.

## Accounts

Passwords are hashed with Argon2. The browser holds a random token in an HttpOnly cookie, and only its hash is stored.
Every query is limited to the signed-in account. Deleting an account also deletes its conversation.

Limits to know before running several server processes: the login limiter and the one-step-at-a-time lock for drafts are
kept in memory, per process.

## Changing the database

Edit `backend/app/models.py`, then from `backend/`:

```bash
alembic revision --autogenerate -m "what changed"
```

It runs at the next start.
