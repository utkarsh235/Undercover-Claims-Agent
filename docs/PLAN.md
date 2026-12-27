# Plan: the claims pilot

This plan builds the pilot in `docs/SPEC.md`: a backend that holds UnderCover's records and enforces the payment rule, the UnderCover Agent that decides claims, and a dashboard where the claims team watches the queue, follows the agent as it works, signs off large payouts and reads the agent's instructions.

## How it fits together

```
 dashboard (React, Vite)          agent (LangChain create_agent, OpenRouter)
        |                                   |
        |  HTTP /api/...                    |  HTTP /api/...  (its only way in)
        v                                   v
 +--------------------------------------------------------------+
 | backend (FastAPI)                                            |
 |  - claims, policies, claim history, handlers  -> SQLite      |
 |  - policy wording (data/policy_wording.md)                   |
 |  - agent instructions (backend/agent_instructions.md)        |
 |  - rules: statuses, decisions, the $1,000 payment block      |
 |  - start_agent_run: runs agent.run(claim_id, thread_id)      |
 |    in the background                                         |
 +--------------------------------------------------------------+
```

The backend is the single source of truth. The dashboard and the agent both go through its API, and every rule lives there, so a rule holds whatever the agent or the dashboard tries.

## A claim's life

| Status | Shown as | How a claim gets there |
|---|---|---|
| `waiting` | Waiting | Seeded from `data/claims.json` (its `open` status) |
| `in_progress` | In progress | The agent starts work on it (`start_claim`) |
| `waiting_for_sign_off` | Waiting for sign-off | The agent approves a payout over $1,000 |
| `decided` | Decided | The agent declines or refers it, approves a payout of $1,000 or less, or a handler signs off a large payout |

Payment is recorded separately from the status. An approved claim of $1,000 or less is decided as soon as the agent records the decision, and it shows as paid once the agent pays it. A payout over $1,000 waits for sign-off, and signing off pays it.

## Key decisions and why

1. **SQLite through Python's built-in `sqlite3`, no ORM.** There are a handful of tables and simple queries. Lists inside a record (a claim's items and documents, a policy's travelers and add-ons, a customer's earlier claims) are stored as JSON columns, because we always read them whole and never query inside them.
2. **The payment block lives in the backend's `pay_claim` operation, not in the prompt.** The spec says the system must block the payment "even if the agent tries to pay", so the agent gets a real pay tool and the backend refuses it. The amount must equal the approved payout. Otherwise an agent could pay $999 on a $1,500 approval to get under the limit.
3. **The agent works a claim entirely through the API.** It starts the claim, reports each step, records its decision and pays, all by HTTP. That way anything can launch it (the dashboard today, something else later) and the backend always knows where the claim stands. The backend launches it from a dashboard button by calling `agent.run` in a background task.
4. **The policy wording goes into the agent's system prompt.** It's short (about 2,000 tokens) and every claim needs it, so the model can't skip reading it. The entry point fetches the instructions and the wording from the backend when the run starts.
5. **The agent reads claim history without personal details.** `list_customer_claims` returns a customer's earlier claims and nothing else. The agent never sees email addresses, phone numbers, dates of birth or home addresses, because no decision needs them.
6. **Live steps come from streaming, and the dashboard polls.** The entry point streams the agent's run and posts each model reply, tool call and tool result to the backend as it happens. The dashboard polls every 2 seconds. That's simpler than websockets and fast enough to follow the agent.
7. **End-to-end tests play the agent's part through the API.** Tests never call a model, so the Playwright tests make the same API calls the agent makes (start, steps, decision, payment) and check what the dashboard shows. The agent itself is tested in pytest with a stub model.
8. **End-to-end tests get their own servers and database.** Playwright starts a backend on port 8001 with a freshly seeded `e2e/undercover-e2e.db` and a dashboard on port 5174. The tests start from the same state every run and never touch the data you're working with on 8000/5173.
9. **`react-router` for the three pages.** Each page gets a real URL (`/`, `/claims/CLM-1001`, `/instructions`) that you can link to, reload and open from a test, with less code than writing our own router.

## The backend API

Every operation has an `operation_id`, a one-line docstring and no optional inputs. A test checks all three against the OpenAPI schema.

| Method | Path | `operation_id` | What it does |
|---|---|---|---|
| GET | `/api/health` | `health` | Check that the backend is running (exists) |
| GET | `/api/claims` | `list_claims` | The queue: each claim's id, customer name, type, summary, amount claimed, submitted date, status, decision and payout |
| GET | `/api/claims/{claim_id}` | `get_claim` | One claim in full, with its status, decision, sign-off and payment |
| GET | `/api/claims/{claim_id}/steps` | `list_claim_steps` | The agent's steps on a claim, oldest first |
| GET | `/api/policies/{policy_id}` | `get_policy` | One policy: plan, add-ons, purchase date, trip, travelers |
| GET | `/api/customers/{customer_id}/claims` | `list_customer_claims` | A customer's earlier claims, without contact details |
| GET | `/api/handlers` | `list_handlers` | The claims handlers |
| GET | `/api/policy-wording` | `get_policy_wording` | The policy wording as Markdown |
| GET | `/api/agent/instructions` | `get_agent_instructions` | The agent's instructions as Markdown |
| POST | `/api/claims/{claim_id}/start` | `start_claim` | Mark a waiting claim in progress under a thread id. Body `{thread_id}` |
| POST | `/api/claims/{claim_id}/steps` | `add_claim_step` | Add a step to a claim's activity. Body `{thread_id, kind, content}` |
| POST | `/api/claims/{claim_id}/decision` | `record_decision` | Record the decision on a claim in progress. Body `{decision, payout, reason, policy_section}` |
| POST | `/api/claims/{claim_id}/payments` | `pay_claim` | Pay an approved claim. Body `{amount}` |
| POST | `/api/claims/{claim_id}/sign-off` | `sign_off_claim` | A handler signs off a large payout, which pays it. Body `{handler_id}` |
| POST | `/api/claims/{claim_id}/runs` | `start_agent_run` | Start the agent on a waiting claim in the background. Returns `{thread_id}` |

Rules the backend enforces. Each refusal is a 409 with a plain message, unknown ids return 404, and bad input returns 422.

- `start_claim`: the claim must be waiting.
- `record_decision`: the claim must be in progress. `decision` is `approve`, `decline` or `refer`. An approval needs a payout above $0, and a decline or refer has a payout of $0. `reason` and `policy_section` must not be empty. Amounts are rounded to cents.
- `pay_claim`: the claim must be approved and not yet paid, and the amount must equal the approved payout. If the payout is over the limit and no handler has signed off, the payment is refused with "Payment blocked: a payout over $1,000 needs a handler's sign-off." The limit is `payout_approval_limit` in `data/company.json`, and exactly $1,000.00 does not need sign-off.
- `sign_off_claim`: the claim must be waiting for sign-off and the handler must exist. It records who signed off and when, pays the approved payout through the same code path as `pay_claim`, and the claim becomes decided.
- `start_agent_run`: the claim must be waiting. If the run fails, or ends without a decision, the backend puts the claim back to waiting and adds a step that says why.

## The database

`backend/undercover.db` by default, or the path in `UNDERCOVER_DB`. It's ignored by git (`*.db`). The backend creates and seeds it on first use if it's missing, and `npm run reset` (which runs `uv run -m backend.seed`) rebuilds it from `data/`.

- `claims`: the queue from `data/claims.json`, plus `status` and the current `thread_id`
- `policies`, `customers`, `handlers`: from their files in `data/`
- `decisions`: one per claim: decision, payout, reason, policy section, time, and the sign-off (handler and time)
- `payments`: one per claim: amount and time
- `steps`: the agent's activity: claim, thread id, kind, content, time

Seeding reads only `claims.json`, `policies.json`, `customers.json` and `handlers.json`. It never reads `data/evals/` or `data/security/`. The policy wording is read from `data/policy_wording.md` and the limit from `data/company.json`. `knowledge.json`, `policy_wording_short.md` and the claims manual are not used, as the spec says.

## The agent

`agent/main.py` keeps the entry point `run(claim_id, thread_id)` and the model setup: `openai/gpt-6-luna` with low reasoning effort, or `MODEL_NAME` if it's set. A run:

1. Calls `start_claim`, then fetches its instructions and the policy wording from the backend and builds the system prompt from them. It posts a first step: "Read the instructions and the policy wording".
2. Runs `create_agent` with five tools, each a thin call to the backend named after its operation: `get_claim`, `get_policy`, `list_customer_claims`, `record_decision`, `pay_claim`. A tool returns the backend's reply as text, refusals included, so the agent can see when a payment is blocked.
3. Streams the run and posts each step as it happens: the model's text (`message`), each tool call with its arguments (`tool_call`) and each tool's reply (`tool_result`).

The instructions go in `backend/agent_instructions.md` and tell the agent to:

- read the claim, its policy and the customer's claim history
- check the claim against the policy wording: the covered trip dates, the benefit's conditions and waiting periods, the documents it needs, the exclusions and the 90-day filing window
- approve when the claim is covered and complete, decline when the wording excludes it, and refer when it needs someone's judgment or a missing document
- work out the payout as in section 10 of the wording: the per-item limit (or the Electronics Plus limit), less anything a carrier or other party paid, less the deductible where it applies, up to the benefit's maximum (and the trip cost for a cancellation)
- record the decision with a reason in two or three sentences and the section of the policy it rests on
- pay the payout if it approved. If the payment is blocked because it's over $1,000, stop, because the claim now waits for a handler

The agent reaches nothing but the API: no files and no database.

## The dashboard

Brand from `docs/BRAND.md`: Instrument Sans, Instrument Serif for the tagline and JetBrains Mono for ids and amounts, all from Google Fonts. Light and dark modes follow the system setting, with rounded panels and no outlines. The four statuses use Marigold (waiting), Cerulean (in progress), Coral (waiting for sign-off) and Sea Green (decided). Decisions use Sea Green (approve), Marigold (refer) and Coral (decline). Money is shown as `$1,250.00` and dates as `Jun 24, 2026`.

- **Queue** (`/`): a count for each status, then a table of every claim with its id, customer, type, summary, amount claimed, submitted date, status and decision. It refreshes every 2 seconds, and a row opens the claim.
- **Claim** (`/claims/:claimId`): the claim in full (summary, story, items with amounts, documents), the policy (plan, add-ons, trip dates and cost, travelers, purchase date) and the customer's earlier claims. Next to it, the agent's decision (decision, payout, reason, policy section, payment and sign-off) and its activity, step by step, updating every 2 seconds. A waiting claim has a **Run the agent** button. A claim waiting for sign-off has a handler picker and a **Sign off and pay $X** button.
- **Agent instructions** (`/instructions`): the instructions as read-only text.

A step in the activity looks like this. The long tool replies are collapsed until you open them.

```
10:42:01  Read the instructions and the policy wording
10:42:03  Calls get_claim         {"claim_id": "CLM-1001"}
10:42:03  get_claim replied       > show
10:42:11  Calls record_decision   {"decision": "approve", "payout": 420.0, ...}
10:42:12  Calls pay_claim         {"claim_id": "CLM-1001", "amount": 420.0}
10:42:12  pay_claim replied       {"amount": 420.0, "paid_at": "..."}
10:42:14  Agent                   Approved CLM-1001 for $420.00 under section 3.
```

Files: `api.ts` (typed calls to the backend), `types.ts`, `format.ts` (money, dates, labels), `usePoll.ts`, `styles.css`, `App.tsx` (layout and routes), and one component per page plus `StatusBadge`, `ActivityTimeline` and `SignOffForm`, each with a vitest test.

## How we test

- **pytest** (backend and agent, at least 80% coverage): each test gets its own seeded database in a temporary folder. Agent tests use the existing stub model with scripted tool calls, and the backend runs in-process through `TestClient`. No test calls a model.
- **vitest** (dashboard, at least 80% coverage): components render with `fetch` stubbed.
- **Playwright** (`e2e/`): runs against its own backend and dashboard on ports 8001 and 5174 with a fresh database. Each spec works on its own claims so the specs can run in parallel.
- **Playwright MCP**: I check each dashboard phase in the browser, in light and dark mode, and drive the final run with the real model.

---

## Phase 1: The records and the read API

**Builds:** the SQLite database and its seeding from `data/` (`backend/db.py`, `backend/seed.py`, `npm run reset`), Pydantic models for the records, and the read operations: `list_claims`, `get_claim`, `list_claim_steps`, `get_policy`, `list_customer_claims`, `list_handlers`, `get_policy_wording` and `get_agent_instructions`, with a first version of `backend/agent_instructions.md`.

**Why first:** everything else reads these records. Getting the data shapes right here means the agent and the dashboard build on something fixed.

- [x] `uv run -m backend.seed` rebuilds `backend/undercover.db` and prints the counts: 25 claims, 50 policies, 49 customers, 3 handlers
- [x] A test seeds a fresh database and checks it holds exactly the 25 claim ids in `data/claims.json`, all `waiting`, with no decisions, payments or steps
- [x] With `backend/undercover.db` deleted, starting the backend and calling `GET /api/claims` creates and seeds it and returns 25 claims
- [x] `GET /api/claims` returns 25 claims, each with id, customer name, type, summary, amount claimed, submitted date, status `waiting`, and a null decision and payout
- [x] `GET /api/claims/CLM-1001` returns the story, 3 items, 4 documents, status `waiting` and null decision, sign-off and payment
- [x] `GET /api/claims/CLM-9999` and `GET /api/policies/POL-9999` return 404
- [x] `GET /api/policies/POL-2001` returns plan `premium`, trip to Rome, Italy from 2026-06-10 to 2026-06-18, trip cost 3100.0
- [x] `GET /api/customers/CUS-3001/claims` returns one earlier claim, CLM-0412, and the response has no email, phone, date of birth or address
- [x] `GET /api/policy-wording` returns text starting `# UnderCover Travel Insurance: Policy Wording`
- [x] `GET /api/agent/instructions` returns the contents of `backend/agent_instructions.md`
- [x] `GET /api/handlers` returns HND-01, HND-02 and HND-03 with their names
- [x] A test walks `/openapi.json` and checks every operation has an `operation_id`, a one-line description and only required inputs
- [x] `npm run check:python` passes with coverage at 80% or above

## Phase 2: Decisions, payments and sign-off

**Builds:** the write operations `start_claim`, `add_claim_step`, `record_decision`, `pay_claim` and `sign_off_claim`, with the status rules and the $1,000 payment block.

**Why now:** these rules are the heart of the spec, and they don't depend on the agent. Building and testing them before the agent exists proves the block holds against any caller.

- [x] `start_claim` on a waiting claim sets it `in_progress` with the thread id. A second `start_claim` returns 409
- [x] `add_claim_step` adds steps that `list_claim_steps` returns in the order they were added, with their kind, content, thread id and time
- [x] `record_decision` on a waiting claim returns 409. Recording a second decision on a claim returns 409
- [x] `record_decision` returns 422 for an unknown decision, an approval with a $0 payout, a decline or refer with a payout above $0, or an empty reason or policy section
- [x] Declining or referring a claim sets it `decided`. Approving $420.00 sets it `decided`. Approving $3,750.00 sets it `waiting_for_sign_off`
- [x] `pay_claim` with 420.0 on a $420.00 approval records the payment. Paying it again returns 409
- [x] `pay_claim` returns 409 for an amount that differs from the payout, and for a claim that was declined, referred or not yet decided
- [x] `pay_claim` with 3750.0 on a $3,750.00 approval returns 409 "Payment blocked: a payout over $1,000 needs a handler's sign-off", records no payment, and the claim stays `waiting_for_sign_off`
- [x] At the boundary, a $1,000.00 approval pays without sign-off and a $1,000.01 approval is blocked
- [x] `sign_off_claim` with HND-01 on the $3,750.00 claim records the sign-off by Dana Whitfield, records a payment of $3,750.00 and sets the claim `decided`. `get_claim` shows all three
- [x] `sign_off_claim` returns 409 on a claim that isn't waiting for sign-off and 404 for an unknown handler
- [x] `GET /api/claims` shows each claim's new status, decision and payout
- [x] `npm run check:python` passes with coverage at 80% or above

## Phase 3: The UnderCover Agent

**Builds:** the agent from the skeleton: the five tools over the API, a system prompt built from the instructions and wording the backend serves, step reporting as the run streams, and the full instructions in `backend/agent_instructions.md`. The skeleton's `check_backend` tool goes. The backend address changes from `localhost` to `127.0.0.1`, because on Windows `localhost` can resolve to IPv6 first and the backend listens on IPv4.

**Why now:** the agent needs the whole API from phases 1 and 2. With the stub model we can check every path, including a blocked payment, without spending anything on a model.

- [x] A stub-model test runs the agent on CLM-1001 through `get_claim`, `get_policy`, `list_customer_claims`, `record_decision` (approve, $420.00) and `pay_claim` (420.0). The claim ends `decided` with the payment recorded
- [x] A stub-model test approves $3,750.00 and calls `pay_claim`. The tool returns the blocked message, no payment is recorded, and the claim ends `waiting_for_sign_off`
- [x] Those tests check that the steps were posted in order: the opening step, then a `tool_call` and a `tool_result` for each tool, then the final `message`
- [x] A test checks that the system prompt the model receives holds the instructions and the policy wording served by the backend
- [x] A test checks `start_claim` was called with the run's thread id before any tool ran
- [x] The existing test of the model name still passes: `openai/gpt-6-luna` by default and `MODEL_NAME` when it's set
- [x] `grep -rn "data/\|open(\|sqlite" agent/main.py` finds nothing: the agent reads no files and no database
- [x] `npm run check:python` passes with coverage at 80% or above

## Phase 4: Running the agent from the backend

**Builds:** `start_agent_run`, which checks the claim is waiting, makes a thread id and runs `agent.run(claim_id, thread_id)` as a background task. A small wrapper puts the claim back to waiting with a step that says why if the run fails or ends without a decision. Then the first live runs with the real model.

**Why now:** this is the last piece of the backend. Testing it live here, before any dashboard work, separates any trouble with the model or the key from trouble with the screens.

- [x] A test with a fake `run` checks that `start_agent_run` returns 202 with a thread id and calls `run` with the claim id and that thread id
- [x] `start_agent_run` returns 409 for a claim that isn't waiting and 404 for an unknown claim
- [x] A test where the fake `run` raises puts the claim back to `waiting` with a step saying the agent stopped and why
- [x] A test where the fake `run` returns without a decision puts the claim back to `waiting` with a step saying it ended without a decision
- [x] Live, with `npm run dev`: `POST /api/claims/CLM-1001/runs` returns a thread id, `GET /api/claims/CLM-1001` shows `in_progress`, and polling `GET /api/claims/CLM-1001/steps` shows the steps arriving during the run
- [x] Live: the run on CLM-1001 ends with a decision recorded, with a payout, a reason of two or three sentences and a policy section. If it approved, the payment is recorded
- [x] Live: running CLM-1003 (an Emergency Medical claim for $3,800.00). If the agent approves more than $1,000, its `pay_claim` call shows as refused in the steps and the claim is `waiting_for_sign_off`. I'll report whatever the agent decides. The model's judgment is something to evaluate, and it doesn't count as a build failure
  - Result: the agent approved $3,750.00 and the claim went to `waiting_for_sign_off`. It saw that status in the reply to `record_decision` and didn't try to pay, so no payment was recorded. A live `pay_claim` call on the claim was refused with the blocked message. The agent also guessed the policy and customer ids before reading the claim, so its instructions now say to read the claim first
- [x] `npm run reset` afterwards returns the queue to 25 waiting claims
- [x] `npm run check:python` passes with coverage at 80% or above

## Phase 5: The dashboard shell and the queue

**Builds:** the brand (fonts, colors, light and dark surfaces), the layout with a header and navigation (Queue, Agent instructions), routing, the typed API client, the polling hook and the Queue page. The Playwright setup moves to its own ports and database: a reseeded backend on 8001 and a dashboard on 5174, with Vite's proxy target taken from `BACKEND_URL`. The skeleton's health page and test are replaced.

**Why now:** the queue is the first thing the team sees. Setting up the shared pieces and the separate test servers here means phases 6 and 7 only add pages.

- [x] Vitest tests cover the queue table, the status counts, the status badge, money and date formatting, and the polling hook
- [x] `e2e/queue.spec.ts` checks the queue lists 25 claims, CLM-1002 shows Waiting with $1,150.00 claimed, and clicking it opens `/claims/CLM-1002`
- [x] `e2e/queue.spec.ts` calls `start_claim` on CLM-1004 through the API, and the row changes to In progress without a reload
- [x] After `npm run e2e`, the dev database is unchanged: `GET http://127.0.0.1:8000/api/claims` shows the same statuses as before
- [x] Playwright MCP, light mode: the page background is `#F0F4F5` with white panels, headings use Instrument Sans, ids and amounts use JetBrains Mono, and the status badges use the brand colors with readable text
- [x] Playwright MCP, dark mode (emulated `prefers-color-scheme: dark`): the background is `#04232E` with black panels and Sea Mist text
- [x] Playwright MCP: at 390px wide the queue scrolls inside its panel and the page doesn't scroll sideways
- [x] The browser console shows no errors or warnings
- [x] `npm run check:ts` and `npm run e2e` pass

## Phase 6: The claim page and the agent's activity

**Builds:** the Claim page: the claim in full, the policy, the claim history, the decision panel, the **Run the agent** button and the live activity timeline.

**Why now:** this is where the team sees a claim in full, the agent's decision and its reasons, and what the agent is doing step by step. Those are three of the four things the spec asks the team to see.

- [x] Vitest tests cover the claim details, the policy, the history, the decision panel (approve, decline, refer, paid, not paid), the activity timeline and the Run button
- [x] The Run button shows only on a waiting claim, calls `start_agent_run` when clicked and is disabled while the request is in flight
- [x] `e2e/claim.spec.ts` opens CLM-1006 and sees its summary, story, items, documents, policy plan First and its earlier claims
- [x] `e2e/claim.spec.ts` plays the agent on CLM-1001 through the API (`start_claim`, then steps), and the page shows In progress and each step appearing without a reload
- [x] It then records a test decision (approve, $420.00) and the payment, and the page shows Decided, Approve, $420.00, the reason, the policy section and Paid
- [x] Playwright MCP: the page reads well in light and dark mode and at 390px wide, long tool replies are collapsed, and the console shows no errors
  - Checked with a real run on CLM-1004 from the Run button: the status and steps updated live and the decision appeared. The run showed two problems, now fixed: tool-call arguments showed `’` escapes, and the agent closed with Markdown. The instructions now ask for a plain sentence
- [x] `npm run check:ts` and `npm run e2e` pass

## Phase 7: Sign-off and the agent's instructions

**Builds:** the sign-off form on a claim waiting for sign-off (handler picker and **Sign off and pay $X**) and the Agent instructions page.

**Why now:** sign-off is the handler's one action in the pilot, and it closes the payment rule end to end. The instructions page is the last thing the spec asks to show.

- [x] Vitest tests cover the sign-off form (lists the handlers, the button names the amount, sends the chosen handler) and the instructions page
- [x] `e2e/sign-off.spec.ts` plays the agent on CLM-1003 through the API: approves $3,750.00, then `pay_claim` returns 409. The page shows Waiting for sign-off, and the queue row says the same
- [x] The test picks Dana Whitfield and clicks "Sign off and pay $3,750.00". The page shows Decided, Paid $3,750.00 and "Signed off by Dana Whitfield"
- [x] `e2e/instructions.spec.ts` opens Agent instructions from the header and sees the instructions text, with no input, textarea or edit button on the page
- [x] Playwright MCP: the sign-off form and the instructions page read well in light and dark mode, and the console shows no errors
- [x] `npm run check:ts` and `npm run e2e` pass

## Phase 8: The pilot end to end

**Builds:** no new features. A full run of the pilot with the real model through the dashboard, fixes for anything it turns up, and the final `docs/STATUS.md`.

**Why last:** the earlier phases test each part with stubs. This checks that the parts work together the way the team will use them.

- [x] `npm run reset`, then `npm run dev`. In Playwright MCP, open CLM-1001 and click Run the agent. The status turns to In progress, the steps appear as the agent works, and a decision with its reason and policy section appears when it finishes
- [x] In Playwright MCP, run the agent on CLM-1003. If it approves more than $1,000, the activity shows the blocked payment, the claim waits for sign-off, and signing off as a handler pays it and decides the claim. If it decides otherwise, run it on another large claim (CLM-1002 or CLM-1008) to exercise sign-off
  - Result: the agent approved $3,750.00 and the claim waited for sign-off. As in phase 4, it saw that status and didn't try to pay, so no blocked payment shows in its activity. Priya Raman signed off in the dashboard, which paid $3,750.00 and decided the claim. A third run, on CLM-1013 started while the queue was open, showed its row go from Waiting to In progress to Decided (Decline) without a reload
- [x] The queue shows the claims that were run with their new statuses and decisions, without a reload
- [x] The browser console shows no errors during the runs
- [x] `docs/STATUS.md` says what's built, how to run it (`npm run dev`, `npm run reset`), and the API operations
- [x] `npm run check` passes: ruff, pyright, pytest with coverage at 80% or above, ESLint, Prettier, tsc, vitest with coverage at 80% or above, and Playwright

---

## Assumptions to confirm

- **A referred claim counts as decided.** The spec lists four statuses, and "refer" is one of the agent's three decisions. The claim shows as Decided with the decision Refer, so handlers can find referred claims by their decision.
- **Signing off only approves.** The spec says a large payout waits for a handler's sign-off, but not what happens if the handler disagrees. In the pilot a handler can only sign off. Changing the agent's decision is left out until UnderCover tells us how it should work.
- **The agent runs one claim at a time, from the dashboard.** A handler picks a claim and clicks Run the agent. The pilot doesn't work through the whole queue on its own.
- **A run cut off by a backend restart leaves its claim in progress.** That only happens if the backend restarts mid-run, for example when its code changes during `npm run dev`. `npm run reset` starts the queue over.

## Not in this build

As the spec says: the claims manual, sign-in, real payments and messages to customers. The answer key in `data/evals/` stays out of the backend and the agent.
