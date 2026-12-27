from tests.conftest import sign_up

TASK = {"title": "Report", "minutes": 120}


def test_everything_needs_a_login(client):
    for path in ("me", "tasks", "events", "habits", "draft", "calendar?start=2026-11-23"):
        assert client.get(f"/api/{path}").status_code == 401
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401


def test_signup_login_logout(client):
    sign_up(client, "Lina@Example.com ")
    assert client.get("/api/me").json()["email"] == "lina@example.com"
    client.post("/api/logout")
    assert client.get("/api/me").status_code == 401
    wrong = {"email": "lina@example.com", "password": "nope"}
    assert client.post("/api/login", json=wrong).status_code == 401
    assert client.post("/api/login", json={**wrong, "password": "a long password"}).status_code == 200
    again = client.post("/api/signup", json={"email": "lina@example.com", "password": "another password", "name": "X"})
    assert again.status_code == 409


def test_repeated_wrong_passwords_are_slowed_down(client):
    wrong = {"email": "nobody@example.com", "password": "nope"}
    codes = [client.post("/api/login", json=wrong).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_people_cannot_reach_each_others_data(client):
    sign_up(client, "a@example.com")
    ids = {
        "tasks": client.post("/api/tasks", json=TASK).json()["id"],
        "events": client.get("/api/events").json()[0]["id"],
        "habits": client.post("/api/habits", json={"title": "Gym", "minutes": 60, "per_week": 2}).json()["id"],
    }
    client.post("/api/plan", json={})
    client.post("/api/draft/answer", json={"approve": True})
    client.post("/api/tasks", json=TASK)
    assert client.post("/api/plan", json={}).json()["draft"]
    session = client.get("/api/calendar?start=2026-11-23").json()["sessions"][0]["id"]

    client.cookies.clear()
    sign_up(client, "b@example.com")
    assert client.get("/api/tasks").json() == []
    assert client.get("/api/calendar?start=2026-11-23").json()["sessions"] == []
    assert client.get("/api/draft").json()["draft"] is None
    assert client.put(f"/api/tasks/{ids['tasks']}", json=TASK).status_code == 404
    assert client.patch(f"/api/sessions/{session}", json={"done": True}).status_code == 404
    for kind, item in ids.items():
        assert client.delete(f"/api/{kind}/{item}").status_code == 404


def test_delete_account_removes_everything(lina):
    lina.post("/api/tasks", json=TASK)
    assert lina.post("/api/plan", json={}).json()["draft"]
    me = {"email": "lina@example.com", "password": "a long password"}
    assert lina.post("/api/me/delete", json={**me, "password": "nope"}).status_code == 401
    assert lina.post("/api/me/delete", json=me).status_code == 204
    assert lina.get("/api/me").status_code == 401
    sign_up(lina)
    assert lina.get("/api/tasks").json() == []


def test_settings_are_validated(lina):
    me = lina.get("/api/me").json()
    me.pop("email")
    assert lina.put("/api/me", json={**me, "day_start": "22:00"}).status_code == 422
    assert lina.put("/api/me", json={**me, "timezone": "Mars/Base"}).status_code == 422
    assert lina.put("/api/me", json={**me, "day_start": "09:30"}).json()["day_start"] == "09:30"
