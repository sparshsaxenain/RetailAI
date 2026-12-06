from pydantic import BaseModel, Field
from typing import Annotated, Literal
from datetime import date
import uuid

class AskRequest(BaseModel):
    question: str = Field(..., description="The question to be asked.")
    as_of_date: date = Field(default_factory=date.today, description="The date for which the question is relevant. Defaults to today's date.")
    customer_id: Annotated[int, Field(gt=0, description="The ID of the customer. Must be a positive integer.")]
    thread_id: uuid.UUID = Field(default_factory=uuid.uuid4)

class AskResponse(BaseModel):
    thread_id: uuid.UUID = Field(..., description="The unique identifier for the conversation thread. This should match the thread_id provided in the request.")
    trace_id: uuid.UUID = Field(default_factory=uuid.uuid4, description="A unique identifier for the request, useful for tracing and debugging.")
    answer: str = Field(..., description="The answer to the question asked.")
    answer_type: Literal["retrieved_fact", "calculated", "not_found", "clarification_needed", "refused", "conflict_flagged"] = Field(..., description="The type of answer provided, indicating how the answer was derived or if there were any issues in providing an answer.")
    citations: list[str] = Field(default_factory=list, description="A list of citations or references that support the answer provided. This can include URLs, document references, or any other relevant sources.")
    tools_invoked: list[str] = Field(default_factory=list, description="A list of tools or methods that were invoked to derive the answer. This can include algorithms, APIs, or any other computational methods used.")
    applied_rules: list[str] = Field(default_factory=list, description="A list of rules or guidelines that were applied in the process of deriving the answer. This can include business rules, regulatory guidelines, or any other relevant criteria.")
    conflicts_detected: list[str] = Field(default_factory=list, description="A list of any conflicts detected during the process of deriving the answer. This can include conflicting information, contradictory rules, or any other discrepancies that were identified.")
    assumptions: list[str] = Field(default_factory=list, description="A list of assumptions made during the process of deriving the answer. This can include any presumptions or conditions that were considered in the analysis.")
    explanation: str = Field(..., description="A detailed explanation of how the answer was derived, including the reasoning process, any calculations performed, and the context in which the answer is valid.")
    as_of_date: date = Field(default_factory=date.today, description="The date for which the answer is relevant. This should match the as_of_date provided in the request.")