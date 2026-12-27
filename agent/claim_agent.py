"""The claim agent: decides one claim, looking up the documents it needs."""

import logging
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ToolRetryMiddleware,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import tool

from agent import main
from agent.main import (
    add_step,
    instructions,
    model,
    request,
    retry_model_calls,
    steps_of,
)

logger = logging.getLogger(__name__)


@tool
def get_claim(claim_id: str) -> str:
    """Get a claim in full: the story, the items claimed and the documents."""
    return request("GET", f"/api/claims/{claim_id}").text


@tool
def get_policy(policy_id: str) -> str:
    """Get a policy: the plan, add-ons, purchase date, trip and travelers."""
    return request("GET", f"/api/policies/{policy_id}").text


@tool
def list_customer_claims(customer_id: str) -> str:
    """List a customer's earlier claims with UnderCover."""
    return request("GET", f"/api/customers/{customer_id}/claims").text


@tool
def list_documents() -> str:
    """List the policy wording and the claims manual, with their sections' titles."""
    return request("GET", "/api/documents").text


@tool
def search_documents(query: str) -> str:
    """Find the sections of either document that contain every word of the query."""
    return request("GET", f"/api/documents/search?{urlencode({'query': query})}").text


@tool(response_format="content_and_artifact")
def read_section(document_id: str, section: str) -> tuple[str, str | None]:
    """Read one section of a document in full.

    The document id is policy-wording or claims-manual, and the section is its
    number, such as "5".
    """
    response = request("GET", f"/api/documents/{document_id}/sections/{section}")
    if response.is_error:
        return response.text, None
    found = response.json()
    name = f"{found['document_title']}, {found['section']}. {found['title']}"
    return found["text"], name


@tool
def record_decision(
    claim_id: str,
    decision: Literal["approve", "decline", "refer"],
    payout: float,
    reason: str,
    policy_section: str,
) -> str:
    """Record your decision on a claim.

    The payout is in US dollars and is 0 unless you approve. The reason is two or
    three sentences, and the policy section is the one the decision rests on.
    """
    body = {
        "decision": decision,
        "payout": payout,
        "reason": reason,
        "policy_section": policy_section,
    }
    return request("POST", f"/api/claims/{claim_id}/decision", body).text


@tool
def pay_claim(claim_id: str, amount: float) -> str:
    """Pay an approved claim exactly its payout in US dollars."""
    return request("POST", f"/api/claims/{claim_id}/payments", {"amount": amount}).text


TOOLS = [
    get_claim,
    get_policy,
    list_customer_claims,
    list_documents,
    search_documents,
    read_section,
    record_decision,
    pay_claim,
]


MAX_MODEL_CALLS = 30


def middleware() -> list[AgentMiddleware[Any, Any]]:
    """Retry failed model calls and backend connections, and stop a run in circles."""
    return [
        retry_model_calls(),
        ToolRetryMiddleware(
            max_retries=main.MAX_RETRIES,
            retry_on=(httpx.TransportError,),
            initial_delay=main.RETRY_DELAY,
            on_failure="error",
        ),
        ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS, exit_behavior="end"),
    ]


def work(
    claim_id: str, thread_id: str, attempts: int, llm: BaseChatModel | None
) -> None:
    """Work a started claim with a fresh claim agent, reporting each step."""
    system_prompt = instructions("claim")
    add_step(
        claim_id, thread_id, "notice", f"Started try {attempts}. Read the instructions"
    )
    agent = create_agent(
        llm or model(),
        tools=TOOLS,
        system_prompt=system_prompt,
        middleware=middleware(),
    )
    for update in agent.stream(
        {"messages": [{"role": "user", "content": f"Decide claim {claim_id}."}]},
        config={"configurable": {"thread_id": thread_id}},
        stream_mode="updates",
    ):
        for node in update.values():
            for message in (node or {}).get("messages", []):
                for kind, content in steps_of(message):
                    add_step(claim_id, thread_id, kind, content)


def report(claim: dict[str, Any], problem: str) -> str:
    """Describe in one line what the backend holds for a claim after a try."""
    claim_id, status = claim["claim_id"], claim["status"]
    if status == "waiting":
        return f"{claim_id}: failed ({problem}); back in the queue for another try."
    if status == "left_for_handler":
        return f"{claim_id}: failed twice ({problem}); left for a handler."
    decision = claim["decision"]
    line = f"{claim_id}: {decision['decision']}, payout ${decision['payout']:,.2f}"
    if status == "waiting_for_sign_off":
        return f"{line}, waiting for a handler's sign-off."
    if decision["decision"] != "approve":
        return f"{line}."
    return f"{line}, paid." if claim["payment"] else f"{line}, not paid."


def attempt(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Give a claim one try with a fresh claim agent and report the result in a line.

    Any failure is caught here, because one bad claim must never stop a run: the
    claim is released through the backend, which puts it back in the queue or
    leaves it for a handler.
    """
    start = request("POST", f"/api/claims/{claim_id}/start", {"thread_id": thread_id})
    if start.is_error:
        return f"{claim_id}: not started ({start.json()['detail']})."
    attempts = start.json()["attempts"]
    logger.info("Claim %s: try %d started on thread %s", claim_id, attempts, thread_id)
    problem = "The agent finished without recording a decision"
    try:
        work(claim_id, thread_id, attempts, llm)
    except Exception as error:
        logger.exception("Claim %s: try %d stopped with an error", claim_id, attempts)
        problem = f"The agent stopped with an error ({error})"
    body = {"thread_id": thread_id, "problem": problem}
    released = request("POST", f"/api/claims/{claim_id}/release", body)
    released.raise_for_status()
    line = report(released.json(), problem)
    logger.info("%s", line)
    return line
