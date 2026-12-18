"""The backend's client for the agent's service, at UNDERCOVER_AGENT if set."""

import logging
import os
from typing import Any

import httpx
from fastapi import HTTPException

AGENT_URL = "http://127.0.0.1:8002"
TIMEOUT = 5
REFUSED = 409
logger = logging.getLogger(__name__)


def client() -> httpx.Client:
    """Return a client for the agent's service."""
    url = os.getenv("UNDERCOVER_AGENT", AGENT_URL)
    return httpx.Client(base_url=url, timeout=TIMEOUT)


def pick_up(claim_id: str) -> None:
    """Tell the agent's service a claim was signed off, so it picks the claim back
    up. The sign-off stands if the service can't be reached."""
    try:
        with client() as service:
            service.post(f"/claims/{claim_id}/pick-up").raise_for_status()
    except httpx.HTTPError as error:
        logger.warning("The agent's service didn't pick up %s: %s", claim_id, error)


def start(kind: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
    """Ask the agent's service to start a dispatch or evaluation, and return its
    answer: the run's id, or its refusal while another run is going."""
    try:
        with client() as service:
            response = service.post(path, json=body)
    except httpx.TransportError as error:
        raise HTTPException(
            503,
            f"The agent's service isn't running, so the {kind} can't start."
            " Start it with npm run dev.",
        ) from error
    if response.status_code == REFUSED:
        raise HTTPException(REFUSED, response.json()["detail"])
    return response.raise_for_status().json()
