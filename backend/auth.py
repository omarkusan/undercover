"""Sign-in: the handler behind each action, from their Supabase Auth token.

The token is checked against the public keys Supabase Auth publishes for the
project at VITE_SUPABASE_URL, so no Supabase secret is needed.
"""

import os
from collections.abc import Callable
from functools import cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Connection, select

from backend import db

AUDIENCE = "authenticated"
ALGORITHMS = ["ES256", "RS256"]
# Supabase's clock and ours can differ by a few seconds, so a token issued just
# "in the future" by our clock, or expired just now, still counts.
CLOCK_LEEWAY_SECONDS = 30
NOT_SIGNED_IN = "Please sign in to do this."
EXPIRED = "Your sign-in has expired or isn't valid. Please sign in again."

Database = Annotated[Connection, Depends(db.database, scope="function")]
bearer = HTTPBearer(auto_error=False)


@cache
def keys() -> jwt.PyJWKClient:
    """The project's public keys, read once from Supabase Auth."""
    url = os.environ["VITE_SUPABASE_URL"].rstrip("/")
    return jwt.PyJWKClient(f"{url}/auth/v1/.well-known/jwks.json")


def email_in(token: str) -> str:
    """The email address in a valid token, or answer 401."""
    try:
        key = keys().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=ALGORITHMS,
            audience=AUDIENCE,
            leeway=CLOCK_LEEWAY_SECONDS,
        )
    except jwt.PyJWTError as error:
        raise HTTPException(401, EXPIRED) from error
    return claims["email"]


def signed_in(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    connection: Database,
) -> dict[str, Any]:
    """The signed-in handler's record, or answer 401 or 403."""
    if credentials is None:
        raise HTTPException(401, NOT_SIGNED_IN)
    email = email_in(credentials.credentials)
    record = connection.execute(
        select(db.handlers.c.record).where(db.handlers.c.email == email)
    ).scalar_one_or_none()
    if record is None:
        raise HTTPException(403, f"{email} isn't one of our claims handlers.")
    return record


SignedIn = Annotated[dict[str, Any], Depends(signed_in)]


def senior(action: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """A check that the signed-in handler can sign off payouts over the limit,
    which every change to the agent or the settings needs."""

    def check(handler: SignedIn) -> dict[str, Any]:
        if not handler["can_approve_over_limit"]:
            raise HTTPException(
                403,
                f"Only a handler who can sign off payouts over the limit can "
                f"{action}, and {handler['name']} can't.",
            )
        return handler

    return check
