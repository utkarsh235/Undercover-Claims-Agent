"""The queue agent: plans a run of the queue and hands each claim to a fresh agent."""

import json
import logging
from collections.abc import Callable
from typing import Any, Literal, TypedDict
from uuid import uuid4

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
    ModelCallLimitMiddleware,
    after_model,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import BaseTool, tool
from langgraph.runtime import Runtime

from agent import claim_agent
from agent.main import instructions, model, request, retry_model_calls

logger = logging.getLogger(__name__)

MAX_REMINDERS = 3
CALLS_PER_CLAIM = 4
EXTRA_CALLS = 10

ClaimModels = Callable[[str], BaseChatModel | None]


class Todo(TypedDict):
    content: str
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


def waiting_claims(run_id: str) -> list[dict[str, Any]]:
    """Ask the backend which waiting claims the run can still take."""
    response = request("GET", f"/api/runs/{run_id}/waiting-claims")
    response.raise_for_status()
    return response.json()


def queue_tools(run_id: str, claim_models: ClaimModels) -> list[BaseTool]:
    """Make the queue agent's tools for one run."""

    @tool
    def list_waiting_claims() -> str:
        """List the waiting claims this run can still take, oldest submitted first."""
        run = request("GET", f"/api/runs/{run_id}").json()
        fields = (
            "claim_id",
            "claim_type",
            "summary",
            "amount_claimed",
            "submitted_on",
            "attempts",
        )
        claims = [{f: c[f] for f in fields} for c in waiting_claims(run_id)]
        new_claims_left = run["max_claims"] - len(run["claim_ids"])
        return json.dumps({"new_claims_left": new_claims_left, "claims": claims})

    @tool
    def write_todos(todos: list[Todo]) -> str:
        """Replace this run's to-do list with every item and its current status."""
        response = request("POST", f"/api/runs/{run_id}/todos", {"todos": todos})
        return "Saved." if response.is_success else response.text

    @tool
    def work_claim(claim_id: str) -> str:
        """Hand one claim to a fresh claim agent, which works and decides it.

        Returns one line: the decision and payout, or what went wrong.
        """
        body = {"claim_id": claim_id}
        taken = request("POST", f"/api/runs/{run_id}/claims", body)
        if taken.is_error:
            return f"{claim_id}: not started ({taken.json()['detail']})."
        return claim_agent.attempt(claim_id, uuid4().hex, claim_models(claim_id))

    return [list_waiting_claims, write_todos, work_claim]


def missed_claims_check(run_id: str) -> AgentMiddleware[Any, Any]:
    """Send the agent back to work when it tries to finish with claims it missed."""
    reminders = 0

    @after_model(can_jump_to=["model"])
    def check_for_missed_claims(
        state: AgentState[Any], _runtime: Runtime[None]
    ) -> dict[str, Any] | None:
        nonlocal reminders
        last = state["messages"][-1]
        if not isinstance(last, AIMessage) or last.tool_calls:
            return None
        missed = waiting_claims(run_id)
        if not missed or reminders >= MAX_REMINDERS:
            return None
        reminders += 1
        ids = ", ".join(c["claim_id"] for c in missed)
        logger.info(
            "Run %s: reminder %d about missed claims %s", run_id, reminders, ids
        )
        reminder = (
            f"Before you finish: these claims are still waiting, and this run can "
            f"still take them: {ids}. Work them with work_claim and keep your "
            "to-do list up to date, then finish with your summary."
        )
        return {"messages": [HumanMessage(reminder)], "jump_to": "model"}

    return check_for_missed_claims


def run(
    run_id: str,
    llm: BaseChatModel | None = None,
    claim_models: ClaimModels = lambda _: None,
) -> str:
    """Work a run of the queue and return the agent's summary for the handlers."""
    found = request("GET", f"/api/runs/{run_id}")
    found.raise_for_status()
    max_claims = found.json()["max_claims"]
    agent = create_agent(
        llm or model(),
        tools=queue_tools(run_id, claim_models),
        system_prompt=instructions("queue"),
        middleware=[
            retry_model_calls(),
            ModelCallLimitMiddleware(
                run_limit=CALLS_PER_CLAIM * max_claims + EXTRA_CALLS,
                exit_behavior="end",
            ),
            missed_claims_check(run_id),
        ],
    )
    claims = "claim" if max_claims == 1 else "claims"
    task = f"Work the queue. This run can take up to {max_claims} {claims}."
    result = agent.invoke({"messages": [{"role": "user", "content": task}]})
    return result["messages"][-1].text
