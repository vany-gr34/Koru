from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from sqlalchemy.exc import IntegrityError

from app.auth import DbDep, Me, MeChanging, check_password, end_login, hasher, start_login
from app.models import Account, Event
from app.planner import hhmm
from app.schemas import Credentials, Profile, ProfileOut, SignUp, to_minutes

router = APIRouter(tags=["account"])


def _out(a: Account) -> ProfileOut:
    return ProfileOut(email=a.email, name=a.name, timezone=a.timezone, day_start=hhmm(a.day_start),
                      day_end=hhmm(a.day_end), max_day_minutes=a.max_day_minutes,
                      focus_minutes=a.focus_minutes, break_minutes=a.break_minutes)


@router.post("/signup", response_model=ProfileOut, status_code=201)
def sign_up(body: SignUp, request: Request, response: Response, db: DbDep):
    account = Account(email=body.email, name=body.name, timezone=body.timezone,
                      password_hash=hasher.hash(body.password))
    db.add(account)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "There is already an account with this email. Try logging in.") from None
    # Rest comes first: everyone starts with their meals protected, and can change them.
    for title, start, end in (("Lunch", 750, 810), ("Dinner", 1170, 1230)):
        db.add(Event(account_id=account.id, title=title, kind="rest", weekdays=list(range(7)),
                     start_min=start, end_min=end))
    start_login(db, account, request, response)
    db.commit()
    return _out(account)


@router.post("/login", response_model=ProfileOut)
def log_in(body: Credentials, request: Request, response: Response, db: DbDep):
    account = check_password(db, body.email, body.password)
    start_login(db, account, request, response)
    db.commit()
    return _out(account)


@router.post("/logout", status_code=204)
def log_out(response: Response, db: DbDep, koru_session: Annotated[str | None, Cookie()] = None):
    end_login(db, koru_session, response)
    db.commit()


@router.get("/me", response_model=ProfileOut)
def me(account: Me):
    return _out(account)


@router.put("/me", response_model=ProfileOut)
def update_me(body: Profile, account: MeChanging, db: DbDep):
    for field, value in body.model_dump().items():
        setattr(account, field, to_minutes(value) if field in ("day_start", "day_end") else value)
    db.commit()
    return _out(account)


@router.post("/me/delete", status_code=204)
async def delete_me(body: Credentials, request: Request, response: Response, account: Me, db: DbDep):
    """Delete the account and everything Koru knows about the person, including the conversation."""
    if body.email != account.email:
        raise HTTPException(400, "Type your own email address to confirm.")
    check_password(db, body.email, body.password)
    await request.app.state.graph.checkpointer.adelete_thread(account.id)
    db.delete(account)
    db.commit()
    response.delete_cookie("koru_session")
