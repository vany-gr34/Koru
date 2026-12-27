from datetime import date, datetime, timedelta

WEEK = "/api/calendar?start=2026-11-23&days=14"


def minutes(value):
    return int(value[:2]) * 60 + int(value[3:])


def approve(client):
    r = client.post("/api/draft/answer", json={"approve": True})
    assert r.status_code == 200, r.text
    return r.json()


def plan(client, **body):
    r = client.post("/api/plan", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def task(client, title="Report", mins=120, **more):
    r = client.post("/api/tasks", json={"title": title, "minutes": mins, **more})
    assert r.status_code == 201, r.text
    return r.json()


def assert_sane(calendar, pause=15, limit=480):
    by_day = {}
    for s in calendar["sessions"]:
        by_day.setdefault(s["date"], []).append((minutes(s["start"]), minutes(s["end"])))
    for day, blocks in by_day.items():
        blocks.sort()
        for (_, end), (start, _) in zip(blocks, blocks[1:]):
            assert start - end >= pause, day
        events = [e for e in calendar["events"] if e["date"] == day]
        for a, b in blocks:
            assert 480 <= a and b <= 1260
            for e in events:
                assert b <= minutes(e["start"]) or minutes(e["end"]) <= a, (day, e["title"])
        committed = sum(minutes(e["end"]) - minutes(e["start"]) for e in events if e["kind"] == "commitment")
        assert sum(b - a for a, b in blocks) + committed <= max(limit, committed)


def test_plan_respects_rest_commitments_breaks_deadlines_and_daily_limit(lina):
    lina.post("/api/events", json={"title": "Class", "weekdays": [0, 2, 3], "start": "08:00", "end": "12:00"})
    task(lina, "Exam", 600, deadline="2026-11-27", priority=5)
    task(lina, "Essay", 300, deadline="2026-12-03")
    lina.post("/api/habits", json={"title": "Gym", "minutes": 60, "per_week": 3, "window": "evening"})
    draft = plan(lina)["draft"]
    assert draft["unfit"] == []
    assert lina.get(WEEK).json()["sessions"] == []  # nothing is saved before approval
    assert approve(lina)["draft"] is None
    calendar = lina.get(WEEK).json()
    assert_sane(calendar)
    exam = [s for s in calendar["sessions"] if s["title"] == "Exam"]
    assert sum(minutes(s["end"]) - minutes(s["start"]) for s in exam) == 600
    assert all("2026-11-25" <= s["date"] <= "2026-11-27" for s in exam)
    gym = [s for s in calendar["sessions"] if s["title"] == "Gym"]
    assert len(gym) == 6 and len({s["date"] for s in gym}) == 6
    assert all(s["start"] >= "17:00" for s in gym)
    assert all(t["unplanned_minutes"] == 0 for t in lina.get("/api/tasks").json())
    assert plan(lina)["draft"] is None  # nothing left to do


def test_overload_is_said_plainly_and_can_be_postponed(lina):
    big = task(lina, "Thesis", 40 * 60, deadline="2026-11-27")
    reply = plan(lina)
    assert "This is 40 h of work by Fri 27 Nov" in reply["message"] and "What can wait?" in reply["message"]
    [unfit] = reply["draft"]["unfit"]
    placed = sum(minutes(s["end"]) - minutes(s["start"]) for s in reply["draft"]["sessions"])
    assert placed > 0 and placed + unfit["minutes"] == 2400
    reply = plan(lina, postpone={big["id"]: "2026-12-11"})
    assert reply["draft"]["unfit"] == []
    approve(lina)
    assert lina.get("/api/tasks").json()[0]["deadline"] == "2026-12-11"
    assert_sane(lina.get(WEEK).json())


def test_important_work_wins_when_not_everything_fits(lina):
    task(lina, "Low", 12 * 60, deadline="2026-11-26", priority=1)
    task(lina, "High", 12 * 60, deadline="2026-11-26", priority=5)
    assert [u["title"] for u in plan(lina)["draft"]["unfit"]] == ["Low"]


def test_missed_work_is_replanned_and_the_rest_stays(lina, clock):
    task(lina, "Report", 180, deadline="2026-12-04")
    plan(lina)
    approve(lina)
    before = lina.get(WEEK).json()["sessions"]
    first = before[0]
    clock(datetime.fromisoformat(f"{first['date']}T{first['end']}") + timedelta(minutes=5))
    calendar = lina.get(WEEK).json()
    assert calendar["sessions"][0]["missed"]
    assert "that's okay" in calendar["notices"][0]["text"]
    draft = plan(lina)["draft"]
    assert [s["change"] for s in draft["sessions"] if s["id"] in {b["id"] for b in before[1:]}] == ["kept"]
    assert [s["change"] for s in draft["sessions"]].count("new") == 1


def test_done_sessions_count_and_undo(lina, clock):
    task(lina, "Report", 180)
    plan(lina)
    approve(lina)
    first = lina.get(WEEK).json()["sessions"][0]
    done = lina.patch(f"/api/sessions/{first['id']}", json={"done": True, "actual_minutes": 120}).json()
    assert done["done"] and done["actual_minutes"] == 120
    assert lina.get("/api/tasks").json()[0]["done_minutes"] == 90
    clock(datetime(2026, 12, 20, 9))
    assert lina.get("/api/tasks").json()[0]["unplanned_minutes"] == 90
    undone = lina.patch(f"/api/sessions/{first['id']}", json={"done": False, "actual_minutes": 5}).json()
    assert undone["actual_minutes"] is None and undone["missed"]


def test_session_in_progress_is_left_alone(lina, clock):
    task(lina, "Report", 90)
    plan(lina)
    approve(lina)
    [s] = lina.get(WEEK).json()["sessions"]
    clock(datetime.fromisoformat(f"{s['date']}T{s['start']}") + timedelta(minutes=30))
    assert plan(lina, reshuffle=True)["draft"] is None


def test_finishing_a_task_early_gives_time_back(lina):
    t = task(lina, "Report", 180)
    plan(lina)
    approve(lina)
    lina.put(f"/api/tasks/{t['id']}", json={"title": "Report", "minutes": 180, "done": True})
    assert lina.get(WEEK).json()["sessions"] == []


def test_new_commitment_moves_only_the_clashing_session(lina):
    task(lina, "Report", 180)
    plan(lina)
    approve(lina)
    first, second = lina.get(WEEK).json()["sessions"]
    lina.post("/api/events", json={"title": "Doctor", "date": first["date"], "start": first["start"],
                                   "end": first["end"]})
    draft = plan(lina)["draft"]
    assert first["id"] in draft["dropped"] and second["id"] not in draft["dropped"]
    approve(lina)
    assert_sane(lina.get(WEEK).json())


def test_draft_is_refreshed_when_the_calendar_changed_meanwhile(lina):
    task(lina)
    stale = plan(lina)["draft"]["sessions"][0]
    lina.post("/api/events", json={"title": "Doctor", "date": stale["date"], "start": "08:00", "end": "12:00"})
    reply = approve(lina)
    assert "refreshed" in reply["message"] and reply["draft"]
    assert lina.get(WEEK).json()["sessions"] == []
    approve(lina)
    assert_sane(lina.get(WEEK).json())


def test_draft_is_refreshed_when_its_times_have_passed(lina, clock):
    task(lina)
    plan(lina)
    clock(datetime(2026, 11, 26, 20, 30))
    assert "refreshed" in approve(lina)["message"]
    approve(lina)
    assert min(s["date"] for s in lina.get(WEEK).json()["sessions"]) >= "2026-11-27"


def test_dismiss_and_double_answer(lina):
    task(lina)
    plan(lina)
    assert lina.get("/api/draft").json()["draft"]
    assert lina.post("/api/draft/answer", json={"approve": False}).json()["draft"] is None
    assert lina.get("/api/draft").json()["draft"] is None
    assert lina.post("/api/draft/answer", json={"approve": True}).status_code == 409
    assert lina.get(WEEK).json()["sessions"] == []


def test_overdue_task_asks_for_a_new_date(lina):
    task(lina, deadline="2026-11-20")
    assert "new date" in plan(lina)["message"]


def test_sunday_evening_plans_next_week(lina, clock):
    clock(datetime(2026, 11, 29, 20, 0))
    task(lina)
    approve_reply = plan(lina)
    assert approve_reply["draft"]["unfit"] == []
    assert all(s["date"] >= "2026-11-30" for s in approve_reply["draft"]["sessions"])


def test_event_rules(lina):
    bad = [{"start": "12:00", "end": "11:00", "weekdays": [1]}, {"start": "10:00", "end": "11:00"},
           {"start": "10:00", "end": "11:00", "weekdays": [1], "date": "2026-11-25"},
           {"start": "25:00", "end": "26:00", "weekdays": [1]}]
    for body in bad:
        assert lina.post("/api/events", json={"title": "X", **body}).status_code == 422


def test_day_levels(lina):
    lina.post("/api/events", json={"title": "Work", "date": "2026-11-26", "start": "08:00", "end": "18:00"})
    calendar = lina.get(WEEK).json()
    levels = {d["date"]: d["level"] for d in calendar["days"]}
    assert levels["2026-11-26"] == "over" and levels["2026-11-27"] == "open"
    assert calendar["notices"][0]["kind"] == "overload"
    assert date.fromisoformat(calendar["days"][0]["date"]).weekday() == 0
