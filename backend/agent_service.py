"""The backend's client for the agent's service, at UNDERCOVER_AGENT if set."""

import logging
import os
from typing import Any

import httpx
from fastapi import HTTPException

AGENT_URL = "http://127.0.0.1:8002"
TIMEOUT = 5
REFUSED = 409
NOT_FOUND = 404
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


def send(path: str, body: dict[str, Any], what: str) -> dict[str, Any]:
    """Ask the agent's service to do something, and return its answer, or its
    refusal while another job is going."""
    try:
        with client() as service:
            response = service.post(path, json=body)
    except httpx.TransportError as error:
        raise HTTPException(
            503,
            f"The agent's service isn't running, so {what}. Start it with npm run dev.",
        ) from error
    if response.status_code in {REFUSED, NOT_FOUND}:
        raise HTTPException(response.status_code, response.json()["detail"])
    return response.raise_for_status().json()


def start(kind: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
    """Ask the agent's service to start a dispatch, an evaluation or a round, and
    return its answer: its id, or its refusal while another job is going."""
    return send(path, body, f"the {kind} can't start")


def stop_round(round_id: str) -> None:
    """Tell the agent's service a round was stopped. The stop stands if the service
    can't be reached."""
    try:
        with client() as service:
            service.post(f"/rounds/{round_id}/stop").raise_for_status()
    except httpx.HTTPError as error:
        logger.warning("The agent's service didn't hear %s stop: %s", round_id, error)
