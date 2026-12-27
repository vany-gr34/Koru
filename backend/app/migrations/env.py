"""Alembic environment. The app runs migrations itself at startup (see app/db.py)."""

from alembic import context

from app.db import connect
from app.models import Base


def run(connection):
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


given = context.config.attributes.get("connection")
if given is not None:
    run(given)
else:
    with connect().begin() as connection:
        run(connection)
