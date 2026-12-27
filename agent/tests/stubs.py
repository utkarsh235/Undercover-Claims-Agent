"""Stub models that give scripted replies in place of a real model."""

from typing import override

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from pydantic import Field


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies and records what it was sent."""

    seen: list = Field(default_factory=list)

    @override
    def bind_tools(self, tools, **kwargs):
        return self

    @override
    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(messages)
        return super()._generate(messages, stop, run_manager, **kwargs)


def call(name, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": name}])


def stub(*replies):
    return StubModel(messages=iter(replies))


def approve(claim_id, payout):
    return call(
        "record_decision",
        claim_id=claim_id,
        decision="approve",
        payout=payout,
        reason="The claim is covered.",
        policy_section="Section 3, Trip Delay",
    )


def decline(claim_id):
    return call(
        "record_decision",
        claim_id=claim_id,
        decision="decline",
        payout=0,
        reason="The claim is not covered.",
        policy_section="Section 9, General exclusions",
    )


class FailingModel(StubModel):
    """A stub model whose first calls fail, as a provider error or timeout would."""

    failures: int = 1

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if self.failures:
            self.failures -= 1
            raise RuntimeError("The provider timed out")
        return super()._generate(messages, stop, run_manager, **kwargs)


def failing(*replies, failures=1):
    return FailingModel(messages=iter(replies), failures=failures)


def refer(claim_id):
    return call(
        "record_decision",
        claim_id=claim_id,
        decision="refer",
        payout=0,
        reason="A required document is missing.",
        policy_section="Section 5, Baggage and Personal Effects; Manual 5",
    )
