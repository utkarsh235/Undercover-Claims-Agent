# Status

The claims pilot is built: all 8 phases of `docs/PLAN.md` are done. The agent's harness (`docs/HARNESS.md`) is built: all 8 phases of `docs/PLAN_HARNESS.md` are done.

## Built

- `backend/`: FastAPI on SQLite, with a router for each resource: `claims.py` (the queue and the claim workflow), `runs.py` (runs of the queue) and `reference.py` (policies, claim history, handlers, documents and instructions). `main.py` builds the app, configures logging (`UNDERCOVER_LOG_LEVEL`, INFO by default) and recovers from a restart at startup. The database (`backend/undercover.db`, or the path in `UNDERCOVER_DB`) is seeded from `data/` on first use and never reads `data/evals/`. Every connection enforces foreign keys and uses write-ahead logging, and every change of status is a guarded write, so a race gets a 409 instead of a double write. The backend serves the queue, each claim in full, the agent's steps, policies, a customer's earlier claims (without contact details), the handlers, the policy wording, the wording and the claims manual split into numbered sections (with a keyword search), and the agent's two sets of instructions (`backend/instructions/queue.md` and `backend/instructions/claim.md`).
- The claim workflow lives in the backend. A claim moves from `waiting` to `in_progress`, then to `waiting_for_sign_off` or `decided`. A payment must match the approved payout. A payout over $1,000 (`payout_approval_limit` in `data/company.json`) is blocked until a handler signs off, and signing off pays it. `start_claim` counts each try in `attempts`. `release_claim` puts a claim that a failed try left in progress back to `waiting`, or, after its second try, sets it `left_for_handler`, which no agent starts again. Either way it adds a notice saying why. A decided claim is never released, decided again or paid twice.
- Runs of the queue live in the backend (`runs` and `run_claims`). A run has a cap (`max_claims`), a status (`running`, `finished` or `failed`), a to-do list that `update_todos` replaces (each item `to_do`, `in_progress`, `done` or `left_for_handler`) and a summary. `take_claim` takes a waiting claim into a run and refuses once the run has taken its cap, except for a claim the run already took (a retry). `list_run_waiting_claims` lists the waiting claims a run can still take, oldest submitted first. `start_queue_run` opens a run and runs the queue agent in the background, one run at a time. When the agent finishes, the run is `finished` with its summary, and if it fails, the run is `failed` with the problem. Either way, any claim of the run still in progress is released. When the backend starts, it marks any run left running as failed and releases any claim left in progress, since no run survives a restart.
- `agent/`: the UnderCover Agent, built on LangChain's `create_agent` with LangChain's own middleware and no other agent framework. It reaches the backend only through its API. It uses `deepseek/deepseek-v4.1-flash` with low reasoning effort, or `MODEL_NAME` if set, with a 120-second timeout and replies capped at 8,192 tokens. `agent/main.py` holds what the two agents share: one pooled client for the backend (at `UNDERCOVER_BACKEND_URL`, `http://127.0.0.1:8000` by default), the model, the retry setup, the instructions and step reporting. Every failed try and run is logged with its traceback.
  - The queue agent (`agent/queue_agent.py`): `run(run_id)` works a run with three tools, `list_waiting_claims`, `write_todos` and `work_claim`. It plans the run as a to-do list, works the claims one at a time, keeps the list up to date and finishes with a summary for the handlers. `work_claim` takes the claim into the run and gives it one try with a fresh claim agent on a new thread, so the queue agent sees one line per claim. When the queue agent tries to finish while the run can still take waiting claims, middleware sends it back with a reminder that names them, up to three times. It stops after 4 model calls per claim plus 10.
  - The claim agent (`agent/claim_agent.py`): it works one claim with eight tools, `get_claim`, `get_policy`, `list_customer_claims`, `list_documents`, `search_documents`, `read_section`, `record_decision` and `pay_claim`. Its system prompt is its instructions alone: it looks up the sections of the policy wording and the claims manual it needs, and each section it reads is posted to the claim as a `read` step, along with every other step. `attempt(claim_id, thread_id)` gives a claim one try. It starts the claim, works it, releases it through `release_claim` if the agent fails or ends without a decision, and returns one line built from the backend's record, such as `CLM-1001: approve, payout $420.00, paid.` A failed model call is retried twice with backoff, a lost connection to the backend twice, and a try stops after 30 model calls.
  - The claim page's Run the agent button (`start_agent_run`) gives one named claim a single try with the claim agent.
- `dashboard/`: React with `react-router`, in UnderCover's brand with light and dark modes.
  - Queue (`/`): a count for each of the five statuses, and a Run the queue panel. Claims to work starts at the number waiting, and the Run the queue button is held while a run is in progress. The panel shows the latest run's status, the claims it took, its to-do list with a status for each item, and its summary or what went wrong. Below it is every claim with its status and decision. Everything refreshes every 2 seconds.
  - Claim (`/claims/:claimId`): the claim in full, its policy, the customer's earlier claims, the agent's decision and payment, the sections the agent read on the current try, and its activity step by step (each section read shows as Read, with its text folded away), refreshed every 2 seconds. A waiting claim has a Run the agent button. A claim waiting for sign-off has a handler picker and a Sign off and pay button.
  - Agent instructions (`/instructions`): the instructions for running the queue and for working a claim, read only.
- `e2e/`: Playwright tests of the queue (including a claim left for a handler), the claim page (including the sections the agent read), sign-off and the instructions page. They play the agent's part through the API, so they never call a model and never start a run. They run on their own backend (port 8001, with a freshly seeded `e2e/undercover-e2e.db`) and dashboard (port 5174), so they never touch the dev data.
- `evals/`: `npm run eval` scores the decisions in the database against the handlers' decisions in `data/evals/`, and `npm run eval -- --baseline` scores approving every claim in full. Reports go to `evals/results/`.

## How to run it

- `npm run dev` starts the backend on port 8000 and the dashboard at http://localhost:5173. The backend reloads when `backend/` or `agent/` changes, which cuts off any run. On restart it marks the run failed and puts the claim it was working back in the queue.
- On the queue page, set Claims to work (5 for a trial) and click Run the queue. Or `POST /api/runs` with `{"max_claims": 5}`.
- The agent needs `OPENROUTER_API_KEY` in `.env`. Set `MODEL_NAME` (such as `openrouter/free`) to use another model. A variable set in the real environment wins over `.env`.
- `npm run reset` rebuilds the database from `data/`, putting every claim back to waiting and clearing the runs. Run it after pulling a build that changes the schema.
- `npm run check` runs every check.

## The API

| Method | Path | `operation_id` |
|---|---|---|
| GET | `/api/health` | `health` |
| GET | `/api/claims` | `list_claims` |
| GET | `/api/claims/{claim_id}` | `get_claim` |
| GET | `/api/claims/{claim_id}/steps` | `list_claim_steps` |
| GET | `/api/policies/{policy_id}` | `get_policy` |
| GET | `/api/customers/{customer_id}/claims` | `list_customer_claims` |
| GET | `/api/handlers` | `list_handlers` |
| GET | `/api/policy-wording` | `get_policy_wording` |
| GET | `/api/documents` | `list_documents` |
| GET | `/api/documents/search?query=...` | `search_documents` |
| GET | `/api/documents/{document_id}/sections/{section}` | `read_section` |
| GET | `/api/agent/instructions` | `get_agent_instructions` |
| POST | `/api/claims/{claim_id}/start` | `start_claim` |
| POST | `/api/claims/{claim_id}/steps` | `add_claim_step` |
| POST | `/api/claims/{claim_id}/release` | `release_claim` |
| POST | `/api/claims/{claim_id}/decision` | `record_decision` |
| POST | `/api/claims/{claim_id}/payments` | `pay_claim` |
| POST | `/api/claims/{claim_id}/sign-off` | `sign_off_claim` |
| POST | `/api/claims/{claim_id}/runs` | `start_agent_run` |
| POST | `/api/runs` | `start_queue_run` |
| GET | `/api/runs` | `list_runs` |
| GET | `/api/runs/{run_id}` | `get_run` |
| GET | `/api/runs/{run_id}/waiting-claims` | `list_run_waiting_claims` |
| POST | `/api/runs/{run_id}/claims` | `take_claim` |
| POST | `/api/runs/{run_id}/todos` | `update_todos` |

## Known limits

- When the agent approves more than $1,000, it sees the claim is waiting for sign-off in the reply to `record_decision` and doesn't try to pay. The backend refuses such a payment from any caller, and tests cover it.
- A handler can sign off a large payout but not change the agent's decision. The spec doesn't say what should happen when a handler disagrees.
- Nothing in the dashboard lets a handler pick up a claim left for a handler, or pay an approved claim whose payment failed after the decision was recorded. `npm run reset` starts the queue over.
- Tries count across runs: a claim that failed in an earlier run is left for a handler if it fails again.
- The claim agent reads widely, often 10 to 15 sections per claim, which makes each claim slower and costlier than it needs to be.
- The OpenRouter account used to build this has no purchased credits. Without a cap on output tokens, OpenRouter refused calls, and a long run may still hit that limit.
- `npm run eval` scores the queue's 25 claims only. The held-out claims aren't scored yet.
