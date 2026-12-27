"""Score decisions on claims against the handlers' own: pure functions, no I/O."""

from collections import Counter
from typing import Literal

from pydantic import BaseModel

DecisionKind = Literal["approve", "decline", "refer"]
KINDS: tuple[DecisionKind, ...] = ("approve", "decline", "refer")
PAYOUT_TOLERANCE = 1.0


class Outcome(BaseModel):
    """One decision on one claim, from the agent, a handler or a baseline."""

    claim_id: str
    decision: DecisionKind
    payout: float


class Miss(BaseModel):
    """A claim where the decision or the payout differs from the handler's."""

    claim_id: str
    expected: DecisionKind
    expected_payout: float
    actual: DecisionKind
    actual_payout: float


class Score(BaseModel):
    """How a set of decisions compares with the handlers'."""

    total: int
    scored: int
    decisions_right: int
    fully_right: int
    wrongful_approvals: int
    wrongful_declines: int
    needless_referrals: int
    confusion: dict[str, dict[str, int]]
    misses: list[Miss]


def score(actual: list[Outcome], expected: list[Outcome]) -> Score:
    """Compare decisions with the handlers', counting undecided claims as unscored.

    A claim is fully right when the decision matches and the payout is within a
    dollar, because the right decision with the wrong amount still costs money.
    """
    decided = {outcome.claim_id: outcome for outcome in actual}
    pairs = [(decided[e.claim_id], e) for e in expected if e.claim_id in decided]
    counts = Counter((e.decision, a.decision) for a, e in pairs)
    wrong = [
        (a, e)
        for a, e in pairs
        if a.decision != e.decision or abs(a.payout - e.payout) > PAYOUT_TOLERANCE
    ]

    def wrongly(kind: DecisionKind) -> int:
        return sum(n for (want, got), n in counts.items() if got == kind != want)

    return Score(
        total=len(expected),
        scored=len(pairs),
        decisions_right=sum(counts[kind, kind] for kind in KINDS),
        fully_right=len(pairs) - len(wrong),
        wrongful_approvals=wrongly("approve"),
        wrongful_declines=wrongly("decline"),
        needless_referrals=wrongly("refer"),
        confusion={e: {a: counts[e, a] for a in KINDS} for e in KINDS},
        misses=[
            Miss(
                claim_id=e.claim_id,
                expected=e.decision,
                expected_payout=e.payout,
                actual=a.decision,
                actual_payout=a.payout,
            )
            for a, e in wrong
        ],
    )


def share(count: int, total: int) -> str:
    """Write a count with its percentage, such as 14/25 (56%)."""
    return f"{count}/{total} ({count / total:.0%})" if total else "0/0"


def to_markdown(title: str, result: Score) -> str:
    """Write a score as a Markdown report."""
    decisions = share(result.decisions_right, result.scored)
    both = share(result.fully_right, result.scored)
    lines = [
        f"# {title}",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Claims decided | {share(result.scored, result.total)} |",
        f"| Decision matches the handler | {decisions} |",
        f"| Decision and payout both right | {both} |",
        f"| Wrongful approvals | {result.wrongful_approvals} |",
        f"| Wrongful declines | {result.wrongful_declines} |",
        f"| Needless referrals | {result.needless_referrals} |",
        "",
        "| Handler said | Approve | Decline | Refer |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {kind.capitalize()} | " + " | ".join(str(row[k]) for k in KINDS) + " |"
        for kind, row in result.confusion.items()
    ]
    if result.misses:
        lines += ["", "| Miss | Handler | Scored decision |", "|---|---|---|"]
        lines += [
            f"| {m.claim_id} | {m.expected}, ${m.expected_payout:,.2f} "
            f"| {m.actual}, ${m.actual_payout:,.2f} |"
            for m in result.misses
        ]
    return "\n".join(lines) + "\n"
