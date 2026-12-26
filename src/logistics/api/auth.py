"""Login and user management."""
import time
from collections import defaultdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field

from logistics.api.deps import TOKEN_HOURS, Admin, Db, User, hasher, make_token, password_ok

router = APIRouter(prefix="/api")
Role = Literal["planner", "viewer", "admin"]
Password = Annotated[str, Field(min_length=10, max_length=128)]
Email = Annotated[str, Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]


class Account(BaseModel):
    id: int
    email: str
    role: Role
    is_active: bool = True


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = TOKEN_HOURS * 3600
    user: Account


class NewUser(BaseModel):
    email: Email
    password: Password
    role: Role


class UserChange(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    password: Password | None = None


class Throttle:
    """At most `limit` failed logins per key in `window` seconds. Kept in memory: one server process."""

    def __init__(self, window=900):
        self.window, self.failed = window, defaultdict(list)

    def blocked(self, key, limit) -> bool:
        recent = [t for t in self.failed.get(key, ()) if t > time.monotonic() - self.window]
        if recent:
            self.failed[key] = recent
        else:
            self.failed.pop(key, None)
        return len(recent) >= limit

    def add(self, *keys):
        if len(self.failed) > 10_000:           # do not let an attacker fill the memory
            self.failed.clear()
        for k in keys:
            self.failed[k].append(time.monotonic())


throttle = Throttle()


@router.post("/auth/login", tags=["Login"])
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], request: Request, db: Db) -> Token:
    """Use the email as `username`. Returns a token to send as `Authorization: Bearer ...`."""
    email, client = form.username.strip().lower(), request.client.host if request.client else "?"
    if throttle.blocked(("email", email), 5) or throttle.blocked(("client", client), 30):
        raise HTTPException(429, "Too many failed logins. Try again in 15 minutes.")
    user = db.execute("SELECT * FROM app_user WHERE lower(email) = %s", (email,)).fetchone()
    right = password_ok(user and user["password_hash"], form.password[:128])
    if not right or not user["is_active"]:
        throttle.add(("email", email), ("client", client))
        raise HTTPException(401, "Wrong email or password.", {"WWW-Authenticate": "Bearer"})
    throttle.failed.pop(("email", email), None)
    return Token(access_token=make_token(user), user=Account(**user))


@router.get("/auth/me", tags=["Login"])
def me(user: User) -> Account:
    return Account(**user)


@router.get("/users", tags=["Users (admin)"])
def users(admin: Admin, db: Db) -> list[Account]:
    return db.execute("SELECT id, email, role, is_active FROM app_user ORDER BY id").fetchall()


def create(db, email: str, password: str, role: str) -> dict:
    return db.execute("INSERT INTO app_user (email, password_hash, role) VALUES (%s,%s,%s) RETURNING id, email, role, is_active",
                      (email.strip().lower(), hasher.hash(password), role)).fetchone()


@router.post("/users", status_code=201, tags=["Users (admin)"])
def add_user(new: NewUser, admin: Admin, db: Db) -> Account:
    try:
        with db.transaction():
            return create(db, new.email, new.password, new.role)
    except UniqueViolation:
        raise HTTPException(409, "This email already has an account.") from None


@router.patch("/users/{user_id}", tags=["Users (admin)"])
def change_user(user_id: int, change: UserChange, admin: Admin, db: Db) -> Account:
    """Accounts are switched off, never deleted, so past decisions keep their author."""
    if user_id == admin["id"] and (change.is_active is False or change.role not in (None, "admin")):
        raise HTTPException(409, "You cannot remove your own admin access.")
    with db.transaction():
        row = db.execute("""UPDATE app_user SET role = COALESCE(%s, role), is_active = COALESCE(%s, is_active),
            password_hash = COALESCE(%s, password_hash) WHERE id = %s RETURNING id, email, role, is_active""",
            (change.role, change.is_active, hasher.hash(change.password) if change.password else None, user_id)).fetchone()
    if row is None:
        raise HTTPException(404, "No such user.")
    return row
