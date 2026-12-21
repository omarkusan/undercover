"""A stand-in for Supabase Auth in the tests: tokens signed with a key of its own,
and that key served as Supabase Auth serves the project's public keys."""

import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from backend import auth

KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())
EMAILS = {
    "dana": "dana.whitfield@undercover.example",
    "marcus": "marcus.oyelaran@undercover.example",
    "priya": "priya.raman@undercover.example",
    "stranger": "someone@example.com",
}


class Keys:
    """Hands out the stand-in's public key, as PyJWKClient hands out Supabase's."""

    def get_signing_key_from_jwt(self, token: str) -> SimpleNamespace:
        return SimpleNamespace(key=KEY.public_key())


def token(email: str, key=KEY, expires_in: int = 3600, clock_ahead: int = 0) -> str:
    """A token as Supabase Auth signs it for a signed-in user, by a clock
    clock_ahead seconds ahead of ours."""
    now = int(time.time()) + clock_ahead
    claims = {
        "sub": email,
        "email": email,
        "aud": auth.AUDIENCE,
        "role": "authenticated",
        "iat": now,
        "exp": now + expires_in,
    }
    return jwt.encode(claims, key, algorithm="ES256")


def as_handler(name: str = "dana", **kwargs) -> dict[str, str]:
    """The headers of a request from a signed-in handler: dana, marcus or priya."""
    return {"Authorization": f"Bearer {token(EMAILS[name], **kwargs)}"}


@pytest.fixture(autouse=True)
def stand_in_auth(monkeypatch):
    """Check sign-ins against the stand-in's key, never Supabase's."""
    monkeypatch.setattr(auth, "keys", Keys)


def change_settings(client, handler: str = "dana", **changes):
    """Change some of the settings through the API, as a handler: dana by default."""
    values = client.get("/api/settings").json()["values"] | changes
    return client.put("/api/settings", json=values, headers=as_handler(handler))
