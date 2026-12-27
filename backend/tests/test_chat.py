from tests.test_planning import WEEK, approve, assert_sane, minutes, plan, task


def say(client, message="…"):
    r = client.post("/api/chat", json={"message": message})
    assert r.status_code == 200, r.text
    return r.json()


def sessions(client):
    return client.get(WEEK).json()["sessions"]


BRAIN_DUMP = {
    "tasks": [{"title": "Exam", "hours": 6, "deadline": "2026-11-27", "priority": 5},
              {"title": "Call mom", "hours": 0.25}],
    "events": [{"title": "Unavailable", "kind": "commitment", "date": "2026-11-25", "start": "14:00", "end": "18:00"}],
    "habits": [{"title": "Gym", "minutes": 60, "per_week": 3}],
}


def test_brain_dump_to_calendar(lina, model):
    model.says(BRAIN_DUMP)
    reply = say(lina, "Exam Friday, gym 3x, Wednesday afternoon is gone, call mom sometime")
    assert "Wednesday 2026-11-25 09:00" in model.prompts[0]
    assert len(reply["draft"]["summary"]) == 4
    assert [e["title"] for e in reply["draft"]["events"]] == ["Unavailable"]
    assert lina.get("/api/tasks").json() == []
    approve(lina)
    assert {t["title"] for t in lina.get("/api/tasks").json()} == {"Exam", "Call mom"}
    assert_sane(lina.get(WEEK).json())


def test_correcting_a_waiting_draft_replaces_it(lina, model):
    model.says(BRAIN_DUMP, {"tasks": [{"title": "Exam", "hours": 2, "deadline": "2026-11-27"}]})
    say(lina)
    reply = say(lina, "only the exam, 2 hours")
    assert "Call mom" in model.prompts[1]
    assert {s["title"] for s in reply["draft"]["sessions"]} == {"Exam"}
    approve(lina)
    assert [t["title"] for t in lina.get("/api/tasks").json()] == ["Exam"]


def test_model_down_keeps_the_draft(lina, model):
    model.says(None, BRAIN_DUMP, None)
    reply = say(lina)
    assert reply["failed"] and reply["draft"] is None
    say(lina)
    reply = say(lina)
    assert reply["failed"] and reply["draft"] and "still here" in reply["message"]
    assert "Done" in approve(lina)["message"]
    assert sessions(lina)


def test_question_changes_nothing_and_keeps_the_draft(lina, model):
    model.says({"reply": "You're free after 15:00."}, BRAIN_DUMP, {"reply": "Because Friday is the exam."})
    assert say(lina) == {"message": "You're free after 15:00.", "draft": None, "failed": False}
    say(lina)
    reply = say(lina, "why?")
    assert reply["message"].startswith("Because") and reply["draft"]
    approve(lina)


def test_move_to_a_day_and_to_a_time(lina, model):
    task(lina, "Gym plan", 60, deadline="2026-11-26")
    plan(lina)
    approve(lina)
    model.says({"edits": [{"target": "gym plan", "action": "move", "date": "2026-11-28"}]},
               {"edits": [{"target": "Gym plan", "action": "move", "date": "2026-11-28", "start": "16:00"}]},
               {"edits": [{"target": "Gym plan", "action": "move", "date": "2026-11-27", "start": "12:45"}]})
    say(lina)
    approve(lina)
    [s] = sessions(lina)
    assert s["date"] == "2026-11-28"
    assert lina.get("/api/tasks").json()[0]["deadline"] == "2026-11-28"  # they chose a later day
    say(lina)
    approve(lina)
    assert [(s["date"], s["start"], s["end"]) for s in sessions(lina)] == [("2026-11-28", "16:00", "17:00")]
    reply = say(lina)  # that's lunch
    assert any("isn't free" in line for line in reply["draft"]["summary"])
    approve(lina)
    assert_sane(lina.get(WEEK).json())


def test_moving_onto_another_session_makes_room(lina, model):
    task(lina, "Report", 90, priority=5)
    task(lina, "Reading", 90)
    plan(lina)
    approve(lina)
    before = {s["title"]: s for s in sessions(lina)}
    target = before["Reading"]
    model.says({"edits": [{"target": "Report", "action": "move", "date": target["date"], "start": target["start"]}]})
    say(lina)
    approve(lina)
    after = {s["title"]: s for s in sessions(lina)}
    assert (after["Report"]["date"], after["Report"]["start"]) == (target["date"], target["start"])
    assert len(after) == 2
    assert_sane(lina.get(WEEK).json())


def test_remove_update_and_unknown_titles(lina, model):
    task(lina, "Report", 60)
    task(lina, "Reading", 60)
    plan(lina)
    approve(lina)
    model.says({"edits": [{"target": "Reading", "action": "remove"}, {"target": "Report", "action": "update", "hours": 3},
                          {"target": "Taxes", "action": "remove"}]})
    assert "“Taxes”" in " ".join(say(lina)["draft"]["summary"])
    approve(lina)
    assert [(t["title"], t["minutes"], t["unplanned_minutes"]) for t in lina.get("/api/tasks").json()] == [("Report", 180, 0)]
    assert {s["title"] for s in sessions(lina)} == {"Report"}


def test_feeling_unwell_clears_the_day(lina, model):
    task(lina, "Report", 240, deadline="2026-12-01")
    plan(lina)
    approve(lina)
    assert any(s["date"] == "2026-11-25" for s in sessions(lina))
    model.says({"free_days": ["2026-11-25"]})
    assert say(lina, "I'm sick today")["draft"]["unfit"] == []
    approve(lina)
    assert all(s["date"] > "2026-11-25" for s in sessions(lina))
    assert sum(minutes(s["end"]) - minutes(s["start"]) for s in sessions(lina)) == 240


def test_nonsense_from_the_model_is_reported_not_saved(lina, model):
    model.says({"events": [{"title": "Party", "kind": "rest", "start": "late", "end": "25:00", "date": "someday"}]},
               {"tasks": [{"title": "Exam", "hours": 2, "deadline": "31/12"}],
                "events": [{"title": "Party", "kind": "rest", "start": "22:00", "end": "02:00", "date": "2026-11-27"}],
                "edits": [{"target": "Exam", "action": "move", "date": "2026-11-27", "start": "noon"}]})
    assert "Party" in say(lina)["message"]
    reply = say(lina)
    assert "couldn't use: Party" in reply["message"] and reply["draft"]
    approve(lina)
    assert len(lina.get("/api/events").json()) == 2  # only lunch and dinner
