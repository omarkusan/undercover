"""The claim agent's tools, which reach our records only through the backend."""

from typing import Literal

import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, Field

BACKEND_URL = "http://localhost:8000"


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


@tool
def get_claim(claim_id: str) -> str:
    """Get a claim: the customer's story, the items claimed and the documents."""
    with backend() as client:
        return client.get(f"/api/claims/{claim_id}").text


@tool
def get_policy(policy_id: str) -> str:
    """Get a policy: the plan, add-ons, purchase date, trip dates and travelers."""
    with backend() as client:
        return client.get(f"/api/policies/{policy_id}").text


@tool
def get_claim_history(customer_id: str) -> str:
    """Get a customer's earlier claims."""
    with backend() as client:
        return client.get(f"/api/customers/{customer_id}/claims").text


@tool(response_format="content_and_artifact")
def read_section(
    document: Literal["wording", "manual"], section: int
) -> tuple[str, str | None]:
    """Read one numbered section of the policy wording or the claims manual."""
    with backend() as client:
        response = client.get(f"/api/documents/{document}/sections/{section}")
    if response.is_error:
        return response.text, None
    found = response.json()
    return f"{found['title']}\n\n{found['text']}", found["title"]


Benefit = Literal[
    "trip_cancellation",
    "trip_interruption",
    "trip_delay",
    "baggage_delay",
    "baggage",
    "passport",
    "emergency_medical",
]


class Line(BaseModel):
    """One covered item or expense on a claim."""

    description: str = Field(description="What the item or expense is")
    amount: float = Field(
        description="The total claimed for the line in US dollars, before any limits."
        " For several items, the total for all of them"
    )
    quantity: int = Field(
        default=1,
        ge=1,
        description="How many separate items the line holds, such as 3 for three"
        " shirts. A pair or a set is one item",
    )
    kind: Literal[
        "item", "electronics", "cash", "expense", "hotel", "meals_without_receipts"
    ] = Field(
        description=(
            "item: a belonging, or a pair or set that counts as one item. "
            "electronics: only a phone, tablet, laptop, camera or its lens, e-reader"
            " or smartwatch; any other device is an item. "
            "cash: cash that was lost or stolen. "
            "expense: any other cost with a receipt, such as a medical bill, a meal,"
            " a taxi, a fee or a prepaid trip cost. "
            "hotel: a hotel during a trip delay. "
            "meals_without_receipts: meals during a trip delay with no receipts."
        )
    )
    nights: int = Field(default=0, description="For a hotel, the number of nights")
    hours: float = Field(
        default=0,
        description="For meals without receipts, the length of the delay in hours",
    )


@tool(parse_docstring=True)
def calculate_payout(
    policy_id: str, benefit: Benefit, lines: list[Line], paid_by_others: float = 0.0
) -> str:
    """Work out the payout on an approved claim with UnderCover's payout rules.

    Args:
        policy_id: The customer's policy id
        benefit: The benefit the claim is paid under
        lines: The covered items and expenses, one for each line of the claim, with
            any excluded ones left out. A pair or a set counts as one item
        paid_by_others: Anything a carrier, hotel or other party has paid or
            refunded for the same loss

    Returns:
        The calculation, the payout and whether it needs sign-off
    """
    with backend() as client:
        return client.post(
            f"/api/policies/{policy_id}/payout",
            json={
                "benefit": benefit,
                "lines": [line.model_dump() for line in lines],
                "paid_by_others": paid_by_others,
            },
        ).text


@tool
def decide_claim(
    claim_id: str,
    decision: Literal["approve", "decline", "refer"],
    payout: float,
    reasons: str,
    policy_section: str,
) -> str:
    """Record your decision on a claim, its payout, reasons and policy section."""
    with backend() as client:
        return client.post(
            f"/api/claims/{claim_id}/decision",
            json={
                "decision": decision,
                "payout": payout,
                "reasons": reasons,
                "policy_section": policy_section,
            },
        ).text


TOOLS = [
    get_claim,
    get_policy,
    get_claim_history,
    read_section,
    calculate_payout,
    decide_claim,
]
