"""Tests run offline: a scripted language model, a fixed clock and a throwaway database.

Set KORU_TEST_DATABASE_URL to an empty Postgres database to run the same tests there.
"""

import os
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import auth, planner
from app.agent.llm import LLMUnavailable
from app.agent.understand import Understood
from app.config import settings
from app.main import app

WEDNESDAY = datetime(2026, 11, 25, 9, 0)


@pytest.fixture(autouse=True)
def database(monkeypatch, tmp_path):
    url = os.environ.get("KORU_TEST_DATABASE_URL")
    monkeypatch.setattr(settings, "database_url", url or f"sqlite:///{tmp_path}/test.db")
    if url:
        engine = create_engine(settings.sqlalchemy_url)
        with engine.begin() as connection:
            connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        engine.dispose()
    auth._failures.clear()


@pytest.fixture
def clock(monkeypatch):
    def set_to(moment):
        monkeypatch.setattr(planner, "local_now", lambda account: moment)

    set_to(WEDNESDAY)
    return set_to


@pytest.fixture
def client(clock):
    with TestClient(app) as c:
        yield c


def sign_up(client, email="lina@example.com"):
    r = client.post("/api/signup", json={"email": email, "password": "a long password", "name": "Lina"})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def lina(client):
    sign_up(client)
    return client


@pytest.fixture
def model(monkeypatch):
    """`model.says(...)` scripts the next answers; an exception means the model is down."""
    class Model:
        answers, prompts = [], []

        def says(self, *answers):
            self.answers = list(answers)

        def ask(self, schema, prompt):
            self.prompts.append(prompt)
            answer = self.answers.pop(0)
            if answer is None:
                raise LLMUnavailable("down")
            return Understood.model_validate(answer)

    fake = Model()
    fake.prompts = []
    monkeypatch.setattr("app.agent.understand.ask", fake.ask)
    return fake
