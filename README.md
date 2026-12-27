# UnderCover: an AI claims agent that knows when to stop

[![check](https://github.com/utkarsh235/undercover/actions/workflows/check.yml/badge.svg)](https://github.com/utkarsh235/undercover/actions/workflows/check.yml)

An LLM agent works a queue of travel insurance claims. It reads each claim, looks up the rules, then approves, declines or refers it. The code around the agent makes sure it can't pay twice, can't pay over $1,000 without a person signing off, and can't leave a claim stuck when something fails.

**Built with** Python, FastAPI, LangChain, SQLite, React, TypeScript, pytest and Playwright.

![The claims queue after a run of three claims](docs/images/queue.png)

![A claim over $1,000 waiting for a handler to sign off](docs/images/sign-off.png)

*The screenshots show the real agent loop and backend driven by scripted model replies, not a live model run. All customers and claims are invented.*

## How it works

```mermaid
flowchart LR
    H[Claims handler] --> D[React dashboard]
    D --> B[FastAPI backend]
    B --> Q[Queue agent<br/>plans the run]
    Q -->|one claim at a time| C[Claim agent<br/>fresh context per claim]
    C -->|look up rules, record decision| B
    B --> S[(SQLite)]
    E[evals/] -->|compare with handlers| S
```

- **Queue agent:** plans the run as a to-do list, hands out claims one at a time and is sent back if it tries to finish with claims missed.
- **Claim agent:** starts each claim with a clean context. It finds the policy and manual sections it needs with search and read tools, instead of receiving every document in its prompt.
- **Backend:** owns every rule that must hold whatever the model does.

## What happens when things go wrong

| Problem | What happens |
|---|---|
| The model call times out or fails | Retried twice with backoff |
| The agent crashes or never decides | The claim goes back to the queue; after a second failure it's left for a person |
| The agent tries to pay more than $1,000 | The backend refuses until a handler signs off |
| A claim is paid twice | The second payment is refused with a 409 |
| The server restarts mid-run | The run is marked failed and its claims are released |
| The agent loops | It stops at a fixed number of model calls |

Tests cover these with stub models, so the suite needs no API key. [docs/DESIGN.md](docs/DESIGN.md) explains the choices and the alternatives.

## Evaluation

`npm run eval` compares the agent's recorded decisions with human handlers' decisions on the same 25 claims. It reports decision accuracy, exact payouts, wrongful approvals, wrongful declines and needless referrals.

| | Decision right | Decision and payout right |
|---|---|---|
| Baseline: approve every claim in full | 14/25 (56%) | 5/25 (20%) |

The baseline shows why accuracy on the decision alone is misleading: paying everyone gets over half of them "right". The agent and backend never read the answer key, and a test checks that.

## Run it

You need [uv](https://docs.astral.sh/uv/), Node 24 or 26, and an [OpenRouter](https://openrouter.ai/) API key.

```bash
uv sync
npm install
cp .env.example .env    # then add your OPENROUTER_API_KEY
npm run dev             # dashboard at http://localhost:5173
```

Set **Claims to work** to 5 for a first run. Then:

```bash
npm run eval                 # score what the agent decided
npm run eval -- --baseline   # score the baseline (no API key needed)
npm run check                # lint, types, unit and end-to-end tests
npm run reset                # start the queue over
```

## Limits

- Claims are worked one at a time, so a full queue is slow.
- A handler can sign off a payout but can't yet change the agent's decision.
- There's no sign-in, so this isn't ready for real customer data.
- The evaluation set is small: 25 claims means one claim is worth 4 points.

## Credits

I built this on the UnderCover project from Ed Donner's course [AI FDE: The Forward Deployed Engineer & Agentic AI Architect](https://edwarddonner.com/2026/10/14/ai-fde-the-forward-deployed-engineer-agentic-ai-architect/). The course supplied the scenario, the claims data, the product briefs and the starter skeleton. The backend, agents, dashboard, tests and evaluation were built from those briefs with Claude Code as my coding agent, working from plans I reviewed.
