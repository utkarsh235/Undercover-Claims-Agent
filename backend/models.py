"""The shapes of UnderCover's records in the API."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Status = Literal[
    "waiting", "in_progress", "waiting_for_sign_off", "decided", "left_for_handler"
]
DecisionKind = Literal["approve", "decline", "refer"]
StepKind = Literal["message", "tool_call", "tool_result", "notice", "read"]
RunStatus = Literal["running", "finished", "failed"]
TodoStatus = Literal["to_do", "in_progress", "done", "left_for_handler"]


class Item(BaseModel):
    description: str
    category: str
    amount: float


class Document(BaseModel):
    name: str
    type: str
    content: str


class Decision(BaseModel):
    decision: DecisionKind
    payout: float
    reason: str
    policy_section: str
    decided_at: str


class SignOff(BaseModel):
    handler_id: str
    handler_name: str
    signed_off_at: str


class Payment(BaseModel):
    amount: float
    paid_at: str


class ClaimSummary(BaseModel):
    claim_id: str
    customer_name: str
    claim_type: str
    summary: str
    amount_claimed: float
    submitted_on: str
    status: Status
    attempts: int
    decision: DecisionKind | None
    payout: float | None


class ClaimState(BaseModel):
    claim_id: str
    status: Status
    thread_id: str | None
    attempts: int
    decision: Decision | None
    sign_off: SignOff | None
    payment: Payment | None


class Claim(ClaimState):
    policy_id: str
    customer_id: str
    customer_name: str
    claim_type: str
    submitted_on: str
    incident_date: str
    incident_location: str
    summary: str
    story: str
    items: list[Item]
    amount_claimed: float
    documents: list[Document]


class Trip(BaseModel):
    destination: str
    departs_on: str
    returns_on: str
    trip_cost: float


class Policy(BaseModel):
    policy_id: str
    customer_id: str
    plan: str
    add_ons: list[str]
    purchased_on: str
    sold_through: str
    trip: Trip
    travelers: list[str]
    status: str


class PreviousClaim(BaseModel):
    claim_id: str
    filed_on: str
    incident_date: str
    claim_type: str
    summary: str
    outcome: str
    amount_paid: float


class Handler(BaseModel):
    handler_id: str
    name: str
    role: str


class Step(BaseModel):
    step_id: int
    thread_id: str
    kind: StepKind
    content: str
    created_at: str


class Text(BaseModel):
    text: str


class SectionTitle(BaseModel):
    section: str
    title: str


class DocumentContents(BaseModel):
    document_id: str
    title: str
    sections: list[SectionTitle]


class Section(BaseModel):
    document_id: str
    document_title: str
    section: str
    title: str
    text: str


class SearchHit(BaseModel):
    document_id: str
    document_title: str
    section: str
    title: str
    lines: list[str]


class AgentInstructions(BaseModel):
    queue: str
    claim: str


class AgentRun(BaseModel):
    thread_id: str


class Todo(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    content: str = Field(min_length=1)
    status: TodoStatus


class Run(BaseModel):
    run_id: str
    status: RunStatus
    max_claims: int
    started_at: str
    finished_at: str | None
    todos: list[Todo]
    summary: str | None
    claim_ids: list[str]


class NewTodos(BaseModel):
    todos: list[Todo]


class NewRun(BaseModel):
    max_claims: int = Field(ge=1)


class TakeClaim(BaseModel):
    claim_id: str = Field(min_length=1)


class StartClaim(BaseModel):
    thread_id: str = Field(min_length=1)


class ReleaseClaim(BaseModel):
    thread_id: str = Field(min_length=1)
    problem: str = Field(min_length=1)


class NewStep(BaseModel):
    thread_id: str = Field(min_length=1)
    kind: StepKind
    content: str


class NewDecision(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    decision: DecisionKind
    payout: float = Field(ge=0)
    reason: str = Field(min_length=1)
    policy_section: str = Field(min_length=1)

    @model_validator(mode="after")
    def payout_fits_decision(self) -> Self:
        if self.decision == "approve" and self.payout <= 0:
            raise ValueError("An approval needs a payout above $0")
        if self.decision != "approve" and self.payout != 0:
            raise ValueError("A decline or referral has a payout of $0")
        return self


class NewPayment(BaseModel):
    amount: float


class NewSignOff(BaseModel):
    handler_id: str
