# Koru

A scheduling platform that looks after the person, not just their tasks. Rest is booked first, work gets a
realistic place around it, and Koru says so plainly when there is too much.

- **Say it your way.** "Exam Friday, gym 3 times, Wednesday afternoon is gone" becomes a draft plan.
- **You decide.** Nothing changes until you approve the draft.
- **Rest is protected.** Meals, family time and nights are never planned over, and sessions get breaks.
- **Honest about overload.** "This is 40 h of work by Friday, and you have about 24 h. What can wait?"
- **Forgiving.** Missed sessions find a new time, without red warnings or streaks.

## Quick start

```bash
cp .env.example .env    # add an AI key to use the chat; everything else works without one
make install
make dev-api            # in one terminal
make dev-web            # in another, then open http://localhost:5173
```

Or run everything with Docker: `make up`, then open http://localhost:8000.

`make test` runs the backend tests. They need no AI key and no database.

## How it is organised

| Path | What it does |
|---|---|
| `backend/app/planner.py` | Builds a draft from your data and changes, and saves it once approved |
| `backend/app/scheduler.py` | OR-Tools solver that places work in free time |
| `backend/app/agent/` | LangGraph agent: understand, propose, ask, commit |
| `backend/app/routes/` | API under `/api` (interactive docs at `/docs`) |
| `backend/app/models.py`, `migrations/` | Database tables; migrations run at startup |
| `web/` | React and TypeScript app |
| `mobile/` | Next step, see `mobile/README.md` |

More detail: [docs/architecture.md](docs/architecture.md)

## Not there yet

Password reset by email, daily check-ins, learning from real durations, reminders, Google Calendar sync and the
mobile app.
