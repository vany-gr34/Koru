"""What the API accepts and returns. Times are local, as HH:MM."""

import re
from datetime import date as Day
from typing import Annotated, Literal
from zoneinfo import available_timezones

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def to_minutes(value: str) -> int:
    return int(value[:2]) * 60 + int(value[3:])


def _time(value: str) -> str:
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d|24:00", value):
        raise ValueError("Use a time like 09:30")
    return value


def _timezone(value: str) -> str:
    if value not in available_timezones():
        raise ValueError("Unknown timezone")
    return value


Time = Annotated[str, AfterValidator(_time)]
Timezone = Annotated[str, AfterValidator(_timezone)]
Weekday = Annotated[int, Field(ge=0, le=6)]


def _email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("Enter a valid email address")
    return value


class Credentials(BaseModel):
    email: Annotated[str, AfterValidator(_email)]
    password: str = Field(max_length=200)


class SignUp(Credentials):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    password: str = Field(min_length=10, max_length=200)
    timezone: Timezone = "Africa/Casablanca"


class Profile(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    timezone: Timezone
    day_start: Time
    day_end: Time
    max_day_minutes: int = Field(ge=30, le=960)
    focus_minutes: int = Field(ge=15, le=240)
    break_minutes: int = Field(ge=0, le=120)

    @model_validator(mode="after")
    def ordered(self):
        if to_minutes(self.day_end) - to_minutes(self.day_start) < 60:
            raise ValueError("The end of your day must be at least an hour after its start")
        return self


class ProfileOut(Profile):
    email: str


class TaskIn(BaseModel):
    title: Title
    minutes: int = Field(ge=15, le=6000)
    deadline: Day | None = None
    priority: int = Field(3, ge=1, le=5)
    done: bool = False


class TaskOut(TaskIn):
    id: str
    done_minutes: int
    planned_minutes: int
    unplanned_minutes: int


class EventIn(BaseModel):
    title: Title
    kind: Literal["commitment", "rest"] = "commitment"
    date: Day | None = None
    weekdays: list[Weekday] = []
    start: Time
    end: Time

    @model_validator(mode="after")
    def coherent(self):
        if to_minutes(self.start) >= to_minutes(self.end):
            raise ValueError("The end must be after the start. Split anything that runs past midnight in two.")
        if bool(self.date) == bool(self.weekdays):
            raise ValueError("Choose either a date or the days it repeats on")
        self.weekdays = sorted(set(self.weekdays))
        return self


class EventOut(EventIn):
    id: str


class HabitIn(BaseModel):
    title: Title
    minutes: int = Field(ge=15, le=240)
    per_week: int = Field(ge=1, le=7)
    window: Literal["any", "morning", "afternoon", "evening"] = "any"


class HabitOut(HabitIn):
    model_config = ConfigDict(from_attributes=True)
    id: str


class SessionPatch(BaseModel):
    done: bool
    actual_minutes: int | None = Field(None, ge=1, le=1440)


class SessionOut(BaseModel):
    id: str
    task_id: str | None
    habit_id: str | None
    title: str
    date: Day
    start: str
    end: str
    done: bool
    actual_minutes: int | None
    missed: bool


class Occurrence(BaseModel):
    id: str
    title: str
    kind: Literal["commitment", "rest"]
    date: Day
    start: str
    end: str


class DayLoad(BaseModel):
    date: Day
    planned_minutes: int
    commitment_minutes: int
    limit_minutes: int
    level: Literal["open", "light", "full", "over"]


class Notice(BaseModel):
    kind: Literal["unplanned", "overload", "slipped"]
    text: str


class CalendarOut(BaseModel):
    now: str
    sessions: list[SessionOut]
    events: list[Occurrence]
    days: list[DayLoad]
    notices: list[Notice]


class DraftSession(BaseModel):
    id: str
    task_id: str | None
    habit_id: str | None
    title: str
    date: Day
    start: str
    end: str
    change: Literal["kept", "moved", "new"]


class Unfit(BaseModel):
    id: str
    title: str
    kind: Literal["task", "habit"]
    minutes: int
    deadline: Day | None


class Draft(BaseModel):
    message: str
    summary: list[str]
    sessions: list[DraftSession]
    events: list[Occurrence]
    dropped: list[str]
    unfit: list[Unfit]


class ChatIn(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class PlanIn(BaseModel):
    reshuffle: bool = False
    postpone: dict[str, Day] = {}


class AnswerIn(BaseModel):
    approve: bool


class AgentReply(BaseModel):
    message: str
    draft: Draft | None = None
    failed: bool = False
