from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.agent.graph import build_graph
from app.config import settings
from app.db import connect, migrate
from app.routes import account, agent, items


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = connect()
    migrate(engine)
    if settings.is_postgres:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import AsyncConnectionPool

        async with AsyncConnectionPool(
                settings.sqlalchemy_url.replace("+psycopg", "", 1), min_size=1, max_size=5, open=False,
                check=AsyncConnectionPool.check_connection,
                kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}) as pool:
            saver = AsyncPostgresSaver(pool)
            await saver.setup()
            app.state.graph = build_graph(saver)
            yield
    else:
        from langgraph.checkpoint.memory import MemorySaver

        app.state.graph = build_graph(MemorySaver())
        yield
    engine.dispose()


app = FastAPI(title="Koru", version="1.0.0", lifespan=lifespan)
for part in (account, items, agent):
    app.include_router(part.router, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok", "database": "postgres" if settings.is_postgres else "sqlite"}


web = Path(settings.web_dist)
if web.is_dir():
    app.mount("/", StaticFiles(directory=web, html=True), name="web")
