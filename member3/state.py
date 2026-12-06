from typing import TypedDict, Literal
from pydantic import BaseModel

class IntentResult(BaseModel):
    intent: Literal[
        "policy", "procedure", "order",
        "eligibility", "refund", "warranty",
        "return_request", "multi_step",
        "what_if", "unknown"
    ]

    order_id: str | None = None
    product_name: str | None = None
    sku: str | None = None
    category: str | None = None
    reason: str | None = None
    hypothetical_days: int | None = None
    hypothetical_tier: str | None = None

class AgentState(TypedDict, total=False):
    # Request information
    trace_id: str
    question: str
    customer_id: str | None
    as_of_date: str

    # Classification
    intent: str
    entities: dict

    # Retrieved information
    evidence: list
    tools_invoked: list
    citations: list
    applied_rules: list
    conflicts_detected: list
    assumptions: list

    # Final response
    answer: str
    answer_type: str
    explanation: str