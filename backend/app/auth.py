"""Accounts and logins. The browser holds a random token in an HttpOnly cookie; we store only its hash."""

import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta, timezone
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as Db

from app.config import settings
from app.db import SessionLocal
from app.models import Account, Login, utcnow

COOKIE = "koru_session"
LIFETIME = timedelta(days=30)
hasher = PasswordHasher()
_DUMMY = hasher.hash(secrets.token_hex(8))
_failures: dict[str, deque] = defaultdict(deque)  # per process; put a shared limiter in front when scaling out
MAX_FAILURES, WINDOW_S = 10, 15 * 60


def get_db():
    with SessionLocal() as db:
        yield db


DbDep = Annotated[Db, Depends(get_db, scope="function")]


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def check_password(db: Db, email: str, password: str) -> Account:
    recent = _failures[email]
    while recent and recent[0] < time.monotonic() - WINDOW_S:
        recent.popleft()
    if len(recent) >= MAX_FAILURES:
        raise HTTPException(429, "Too many attempts. Please try again in 15 minutes.")
    account = db.scalar(select(Account).where(Account.email == email))
    try:
        hasher.verify(account.password_hash if account else _DUMMY, password)
    except VerifyMismatchError:
        account = None
    if account is None:
        recent.append(time.monotonic())
        raise HTTPException(401, "That email and password don't match.")
    _failures.pop(email, None)
    return account


def start_login(db: Db, account: Account, request: Request, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    db.execute(delete(Login).where(Login.expires_at < utcnow()))
    db.add(Login(token_hash=_digest(token), account_id=account.id, expires_at=utcnow() + LIFETIME))
    response.set_cookie(COOKIE, token, max_age=int(LIFETIME.total_seconds()), httponly=True, samesite="lax",
                        secure=settings.cookie_secure or request.url.scheme == "https")


def end_login(db: Db, token: str | None, response: Response) -> None:
    if token:
        db.execute(delete(Login).where(Login.token_hash == _digest(token)))
    response.delete_cookie(COOKIE)


def current_account(db: DbDep, koru_session: Annotated[str | None, Cookie()] = None) -> Account:
    login = db.get(Login, _digest(koru_session)) if koru_session else None
    if login is None:
        raise HTTPException(401, "Please log in.")
    expires = login.expires_at if login.expires_at.tzinfo else login.expires_at.replace(tzinfo=timezone.utc)
    if expires < utcnow():
        raise HTTPException(401, "Please log in again.")
    return db.get(Account, login.account_id)


Me = Annotated[Account, Depends(current_account)]


def changing_account(me: Me, db: DbDep) -> Account:
    """Lock the account for a change, so changes and draft approvals can't interleave."""
    db.refresh(me, with_for_update=True)
    me.version += 1
    return me


MeChanging = Annotated[Account, Depends(changing_account)]
