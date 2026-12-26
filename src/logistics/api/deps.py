"""Shared parts of the API: database connection, settings and access control."""
import hashlib
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from logistics.config import ROOT

TOKEN_HOURS = 8
hasher = PasswordHasher()                     # Argon2id
NOBODY = hasher.hash("no such user")          # checked for unknown emails, so timing reveals nothing


def secret() -> str:
    load_dotenv(ROOT / ".env")
    key = os.getenv("API_SECRET", "")
    if len(key) < 32:
        raise RuntimeError("Set API_SECRET in .env (see .env.example); it needs at least 32 characters.")
    return key


@asynccontextmanager
async def lifespan(app):
    secret()                                  # stop at start-up, not at the first login
    with ConnectionPool(min_size=1, max_size=8, open=True, timeout=10, kwargs={
        "host": os.getenv("DB_HOST", "127.0.0.1"), "port": os.getenv("DB_PORT", "5434"), "dbname": os.environ["POSTGRES_DB"],
        "user": os.environ["POSTGRES_USER"], "password": os.environ["POSTGRES_PASSWORD"], "connect_timeout": 5,
        # Reads need no transaction; anything that writes opens one, so it is saved before the reply is sent.
        "autocommit": True, "row_factory": dict_row}) as pool:
        app.state.pool = pool
        yield


def database(request: Request):
    with request.app.state.pool.connection() as conn:
        yield conn


Db = Annotated[Connection, Depends(database)]


# ---------- Passwords and tokens ----------
def password_ok(stored: str | None, given: str) -> bool:
    try:
        return hasher.verify(stored or NOBODY, given) and stored is not None
    except (VerificationError, InvalidHashError):
        return False


def _stamp(password_hash: str) -> str:
    """Changes with the password, so a new password ends all old sessions."""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


def make_token(user: dict) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user["id"]), "pw": _stamp(user["password_hash"]), "iat": now,
                       "exp": now + timedelta(hours=TOKEN_HOURS)}, secret(), algorithm="HS256")


bearer = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def current_user(token: Annotated[str, Depends(bearer)], db: Db) -> dict:
    """The role is read from the database every time, so changes apply at once."""
    refused = HTTPException(401, "Please log in again.", {"WWW-Authenticate": "Bearer"})
    try:
        claims = jwt.decode(token, secret(), algorithms=["HS256"], options={"require": ["exp", "sub", "pw"]})
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise refused from None
    user = db.execute("SELECT id, email, role, password_hash FROM app_user WHERE id = %s AND is_active", (user_id,)).fetchone()
    if user is None or _stamp(user.pop("password_hash")) != claims["pw"]:
        raise refused
    return user


User = Annotated[dict, Depends(current_user)]


def only(*roles):
    def check(user: User) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, f"Only a {' or '.join(roles)} can do this.")
        return user
    return check


Planner = Annotated[dict, Depends(only("planner"))]
Admin = Annotated[dict, Depends(only("admin"))]
