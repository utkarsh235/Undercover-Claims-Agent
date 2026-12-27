"""What the agent and the team look things up in: policies, claim history,
handlers, the documents by section and the agent's instructions."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from backend import documents
from backend.db import DATA, Db, from_row
from backend.models import (
    AgentInstructions,
    DocumentContents,
    Handler,
    Policy,
    PreviousClaim,
    SearchHit,
    Section,
    Text,
)

INSTRUCTIONS = Path(__file__).parent / "instructions"

router = APIRouter(prefix="/api")


@router.get("/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, db: Db) -> Policy:
    """Get one policy with its plan, add-ons, trip and travelers."""
    row = db.execute(
        "SELECT * FROM policies WHERE policy_id = ?", (policy_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Policy {policy_id} not found")
    return Policy.model_validate(from_row(row))


@router.get("/customers/{customer_id}/claims", operation_id="list_customer_claims")
def list_customer_claims(customer_id: str, db: Db) -> list[PreviousClaim]:
    """List a customer's earlier claims, without their contact details."""
    row = db.execute(
        "SELECT previous_claims FROM customers WHERE customer_id = ?", (customer_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Customer {customer_id} not found")
    return [PreviousClaim.model_validate(c) for c in from_row(row)["previous_claims"]]


@router.get("/handlers", operation_id="list_handlers")
def list_handlers(db: Db) -> list[Handler]:
    """List the claims handlers."""
    rows = db.execute("SELECT * FROM handlers ORDER BY handler_id").fetchall()
    return [Handler.model_validate(dict(row)) for row in rows]


@router.get("/policy-wording", operation_id="get_policy_wording")
def get_policy_wording() -> Text:
    """Get the policy wording as Markdown."""
    return Text(text=(DATA / "policy_wording.md").read_text(encoding="utf-8"))


@router.get("/documents", operation_id="list_documents")
def list_documents() -> list[DocumentContents]:
    """List the policy wording and the claims manual with their sections."""
    return [documents.contents(document_id) for document_id in documents.DOCUMENTS]


@router.get("/documents/search", operation_id="search_documents")
def search_documents(query: Annotated[str, Query(min_length=1)]) -> list[SearchHit]:
    """Find the sections of either document that contain every word of the query."""
    return documents.search(query)


@router.get("/documents/{document_id}/sections/{section}", operation_id="read_section")
def read_section(document_id: str, section: str) -> Section:
    """Read one section of the policy wording or the claims manual."""
    found = documents.find(document_id, section)
    if found is None:
        raise HTTPException(404, f"Section {section} of {document_id} not found")
    return found


@router.get("/agent/instructions", operation_id="get_agent_instructions")
def get_agent_instructions() -> AgentInstructions:
    """Get the instructions for running the queue and for working a claim."""
    return AgentInstructions(
        queue=(INSTRUCTIONS / "queue.md").read_text(encoding="utf-8"),
        claim=(INSTRUCTIONS / "claim.md").read_text(encoding="utf-8"),
    )
