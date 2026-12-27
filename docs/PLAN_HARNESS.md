# Plan: the agent's harness

This plan builds the brief in `docs/HARNESS.md`. In the pilot, our code feeds the agent one claim at a time, along with the whole policy wording. After this build, one run works the whole queue. A queue agent plans the run as a to-do list that the dashboard shows. It hands each claim to a fresh claim agent, and that agent looks up the sections of the wording and the claims manual it needs. Failures are put right automatically, and the backend enforces the cap on a run and the limit of two tries per claim.

The rules in `docs/SPEC.md` stay as they are, including sign-off on payouts over $1,000. So does the tech stack: no new agent framework. The tests never call a model.

## How it fits together

```
 dashboard                         backend (FastAPI, SQLite)
   "Run the queue", 5 claims  -->  POST /api/runs {max_claims: 5}
   to-do list, polled         <--  runs, to-do lists, claims, steps, documents by section
                                       |
                                       | background task
                                       v
                          queue agent  (agent/queue.py, create_agent)
                            tools: list_waiting_claims, write_todos, work_claim
                            harness: model retries, call limit, check for missed claims
                                       |
                    work_claim("CLM-1004"): take_claim (the backend enforces the cap),
                    then a brand-new claim agent on a fresh thread
                                       v
                          claim agent  (agent/claim.py, create_agent)
                            tools: get_claim, get_policy, list_customer_claims,
                                   list_documents, search_documents, read_section,
                                   record_decision, pay_claim
                            harness: model and tool retries, call limit
                                       |
                    reports back in one line, taken from the backend's record:
                    "CLM-1004: approve, payout $86.00, paid."
                    "CLM-1012: failed (...); back in the queue for another try."
```

Both agents reach the backend only through its API, as in the pilot. The backend stays the single source of truth: it holds the to-do list, the cap, the count of tries and the record of every step.

## Key decisions and why

1. **Our own harness on LangChain's `create_agent`, with no new framework.** The brief asks us not to add another agent framework, so `deepagents` isn't used. For retries and call limits I use the middleware that ships with LangChain (`ModelRetryMiddleware`, `ToolRetryMiddleware`, `ModelCallLimitMiddleware`), since it's already part of `create_agent`. The to-do list, the subagent and the lookups are our own tools, because each of them writes to or reads from our backend.
2. **Two agents: one runs the queue, the other decides a claim.** The queue agent only organizes: it plans, hands out claims, retries and writes the summary. It never sees a claim's documents. The claim agent decides one claim and then ends.
3. **The subagent is a tool.** `work_claim(claim_id)` builds a brand-new claim agent with an empty history and a new thread id, runs it to the end and returns one line. The queue agent's context grows by one line per claim rather than by a claim's whole transcript, so step 25 costs about what step 1 did. That's the brief's "fresh helper for each claim".
4. **The one-line report comes from the backend's record, not from the claim agent.** After the claim agent ends, `work_claim` reads the claim back from the backend and describes what is actually recorded. A claim agent that says "approved" without recording anything can't mislead the queue agent.
5. **The cap and the two tries are backend rules.** A queue run takes each claim with `take_claim`, which refuses once the run has taken its cap. `start_claim` counts each try, and `release_claim` decides whether a failed claim goes back to waiting or is left for a handler. The pilot did the same with the payment block: the rule holds whatever the agent does.
6. **The to-do list lives on the run, in the backend.** The agent's `write_todos` tool replaces the whole list each time, the way LangChain's own `write_todos` does. That's simpler than editing single items, and the list is short. I don't use LangChain's `TodoListMiddleware`. Its states don't include "left for a handler", and it keeps the list inside the agent's state, where the dashboard can't read it.
7. **The documents are served by section.** The backend splits the policy wording and the claims manual at their numbered `## N.` headings. The claim agent gets each document's contents, a keyword search and a way to read one section. Its system prompt holds only its instructions. Every section it reads is recorded on the claim as a `read` step, and the claim page lists them.
8. **Failures are handled in layers, each in the cheapest place that can fix it.** See the table below. The one place that catches every exception is `work_claim`, because the brief says that one bad claim must never stop the run. `docs/CODE_STANDARDS.md` asks for exceptions to be handled only when necessary, and this is where it's necessary.
9. **Code makes sure no claim is missed, as well as the instructions.** When the queue agent tries to finish, middleware asks the backend which claims the run can still take. If there are any, the agent gets a reminder that names them and goes back to work. A weak model that stops early is caught, and the reminders stop after three so a stubborn model can't loop.
10. **"Left for a handler" is a new claim status, not a referral.** A referral is a decision on the merits of a claim. A claim that failed twice hasn't been decided by anyone, and counting it as a referral would muddy the scoring against `data/evals/` later.
11. **A run on one named claim skips the queue agent.** The claim page's Run the agent button runs one try with the claim agent, through the same `attempt_claim` wrapper, so the same release rules apply. A single claim gains nothing from a to-do list or an extra layer of model calls.
12. **The end-to-end tests never start a run.** Starting one would call the model. As in the pilot, the end-to-end tests play the agent's part through the API. The run panel is tested in vitest with `fetch` stubbed, and the real thing is checked live with Playwright MCP.

## How failures are put right

| What goes wrong | What handles it | What happens next |
|---|---|---|
| A model call fails or times out | `ModelRetryMiddleware` (2 retries with backoff). The model client gets a 120-second timeout and no retries of its own, so retries happen in one place | The step carries on |
| A call to the backend can't connect or times out | `ToolRetryMiddleware` on `httpx` transport errors only | The tool call carries on. If a decision or payment did go through the first time, the backend refuses the repeat (409), so nothing is decided or paid twice |
| The claim agent goes round in circles | `ModelCallLimitMiddleware`, 30 model calls per claim | The claim agent stops without a decision, then is released as below |
| The claim agent fails, or ends without a decision | `attempt_claim` calls `release_claim` | After a first failure, the claim goes back to waiting and the queue agent tries it again later in the run. After a second, it's left for a handler. The queue agent gets one line in both cases |
| The queue agent tries to finish too soon | The check for missed claims | A reminder naming the claims, up to 3 times |
| The queue agent itself fails | The backend's run wrapper | The run is marked failed with the problem, and any claim of the run still in progress is released |
| The backend restarts during a run | A recovery step at startup | Runs left running are marked failed, and claims left in progress are released (each counts as a try) |

## A claim's life, now

| Status | Shown as | How a claim gets there |
|---|---|---|
| `waiting` | Waiting | Seeded, or released after its first failed try |
| `in_progress` | In progress | `start_claim`, which also counts the try |
| `waiting_for_sign_off` | Waiting for sign-off | The agent approves a payout over $1,000 (unchanged) |
| `decided` | Decided | Unchanged |
| `left_for_handler` | Left for a handler | Released after its second failed try. No agent starts it again |

A to-do item is `to_do`, `in_progress`, `done` or `left_for_handler`. A run is `running`, `finished` or `failed`.

## Changes to the backend API

Every new operation keeps the pilot's rules: an `operation_id`, a one-line docstring and only required inputs.

| Method | Path | `operation_id` | What it does |
|---|---|---|---|
| GET | `/api/documents` | `list_documents` | New. Each document (`policy-wording`, `claims-manual`) with its title and contents: the number and title of each section |
| GET | `/api/documents/search?query=...` | `search_documents` | New. The sections of either document that contain every word of the query, with the matching lines |
| GET | `/api/documents/{document_id}/sections/{section}` | `read_section` | New. One section's text, from its heading up to the next one |
| GET | `/api/agent/instructions` | `get_agent_instructions` | Changed. Returns `{queue, claim}`: both sets of instructions |
| POST | `/api/claims/{claim_id}/start` | `start_claim` | Changed. Also adds 1 to the claim's `attempts` |
| POST | `/api/claims/{claim_id}/release` | `release_claim` | New. Body `{thread_id, problem}`. Puts a claim that this thread left in progress back to waiting, or leaves it for a handler on its second try, with a notice step. It does nothing to any other claim |
| POST | `/api/claims/{claim_id}/runs` | `start_agent_run` | Changed. Runs one try with the claim agent on a named claim |
| POST | `/api/runs` | `start_queue_run` | New. Body `{max_claims}`. Opens a run and starts the queue agent in the background. 202 with the run, or 409 if a run is already in progress |
| GET | `/api/runs` | `list_runs` | New. The runs, newest first |
| GET | `/api/runs/{run_id}` | `get_run` | New. One run: status, cap, times, the claims it took, its to-do list and its summary |
| GET | `/api/runs/{run_id}/waiting-claims` | `list_run_waiting_claims` | New. The waiting claims the run can still take within its cap, oldest submitted first, with their tries |
| POST | `/api/runs/{run_id}/claims` | `take_claim` | New. Body `{claim_id}`. Takes a waiting claim into the run. 409 once the run has taken its cap, unless it's a claim the run already took (a retry) |
| POST | `/api/runs/{run_id}/todos` | `update_todos` | New. Body `{todos: [{content, status}]}`. Replaces the run's to-do list |

Claims gain `attempts` in every claim response. Steps gain the kind `read`. `GET /api/policy-wording` stays, but the agent no longer uses it.

## Changes to the database

- `claims` gains `attempts INTEGER NOT NULL DEFAULT 0`, and its status can be `left_for_handler`.
- `runs`: `run_id`, `status`, `max_claims`, `started_at`, `finished_at`, `todos` (a JSON list) and `summary`.
- `run_claims`: `(run_id, claim_id)`, the claims each run took. This gives a stable count against the cap and tells retries apart from new claims.

The schema changes, so an existing `backend/undercover.db` needs `npm run reset`. Seeding still reads only the four files in `data/` it reads today.

## The agents

`agent/main.py` keeps what both agents share: the backend client, `model()` and step reporting. `agent/claim.py` holds the claim agent and `attempt_claim(claim_id, thread_id)`, and `agent/queue.py` holds the queue agent and `run_queue(run_id)`. Both agents fetch their instructions from the backend, from `backend/instructions/queue.md` and `backend/instructions/claim.md`.

**The model.** The default is `deepseek/deepseek-v4.1-flash` with low reasoning effort, and `MODEL_NAME` still overrides it. The client gets a 120-second timeout.

**The claim agent** works a claim the way section 4 of the manual says: it reads the claim, the policy and the history, then looks up what it needs. Its instructions are written from the policy wording and the manual only. They say that the wording comes first and the manual covers what the wording leaves open. They also say which kinds of sections to read: the plan table, the benefit's section, the exclusions and how a payment is worked out, plus the manual's sections on documents, payouts, interpretation and repeat claims, and anything the claim itself raises. The decision cites the wording's section, and the manual's too when the manual settled it, such as "Section 5, Baggage and Personal Effects; Manual 7, Wild animals". Paying works as before.

**The queue agent's** instructions tell it to:

1. call `list_waiting_claims` to see the claims it can take and how many slots are left
2. write a to-do list with one item per claim it will work, in its chosen order (oldest submitted first, so no customer waits longer than they need to), then "Check for missed claims" and "Write the summary"
3. for each claim, mark the item in progress, call `work_claim`, and then mark the item done or left for a handler, or back to to-do if the claim failed once and will be tried again
4. call `list_waiting_claims` again before finishing, and work anything it lists
5. finish with a short summary for the handlers: what it worked, the decisions and payouts, which claims wait for sign-off, and which are left for a handler and why

**`attempt_claim`** opens the claim agent's activity with a step such as "Started try 1 of 2". It runs a fresh claim agent and calls `release_claim` if the agent fails or ends without a decision. Then it returns one line built from the backend's record of the claim:

- `CLM-1001: approve, payout $420.00, paid.`
- `CLM-1003: approve, payout $3,750.00, waiting for a handler's sign-off.`
- `CLM-1009: decline, payout $0.00.`
- `CLM-1005: failed (The agent stopped with an error (...)); back in the queue for another try.`
- `CLM-1005: failed twice (...); left for a handler.`
- `CLM-1001: approve, payout $420.00, not paid.`

## The dashboard

- **Queue** (`/`): a Run the queue panel with a Claims to work field (it starts at the number of waiting claims, minimum 1) and a Run the queue button, which is disabled while a run is in progress. Below it, the current run: its status, cap, start time and the number of claims taken so far. Then the to-do list, each item with a status chip (To do in Marigold, In progress in Cerulean, Done in Sea Green, Left for a handler in Raspberry), and the summary when the run finishes, or the problem if it failed. Status counts become five tiles, adding Left for a handler in Raspberry, the fifth brand color. Everything refreshes every 2 seconds.
- **Claim** (`/claims/:claimId`): `read` steps show in the activity as Read, followed by the section's name, with the text folded away. A new panel, What the agent read, lists the sections read on the claim's current try.
- **Agent instructions** (`/instructions`): two read-only sections, Running the queue and Working a claim.

## How we test

As in the pilot, with these additions:

- **pytest with stub models.** A queue test scripts a stub model for the queue agent and a separate stub for each claim agent, so it can make one claim fail, fail twice, or succeed on its second try. The retry middleware's delays are set to zero in tests.
- **vitest:** the run panel, the to-do list, `read` steps, What the agent read, the new status and the two sets of instructions.
- **Playwright:** the end-to-end tests still play the agent's part through the API and never start a run.
- **Live runs** with the real model always follow `npm run reset` and are capped at five claims. How the model judges a claim is something to evaluate, not a build failure, so I report its decisions as they come.

---

## Phase 1: The default model and the documents by section

**Builds:** the new default model and the model client's timeout. In the backend, the policy wording and the claims manual split into numbered sections, with three read operations: `list_documents`, `search_documents` and `read_section`. The text before section 1 is section 0, About this document.

**Why first:** the claim agent can't look anything up until the backend serves sections, and every live check after this one uses the new model.

- [x] A test checks that `model()` is `deepseek/deepseek-v4.1-flash` with reasoning effort `low` when `MODEL_NAME` is unset, and `openrouter/free` with no reasoning effort when `MODEL_NAME=openrouter/free`
- [x] `GET /api/documents` returns `policy-wording` with sections 0 to 12 and `claims-manual` with sections 0 to 14, each section with its number and title (such as `9`, `Repeat claims`) and no text
- [x] `GET /api/documents/claims-manual/sections/10` returns "10. Meals without receipts" from its heading up to, but not including, section 11
- [x] `GET /api/documents/policy-wording/sections/1` returns the plan table, including the per-item limits
- [x] `GET /api/documents/claims-manual/sections/99` and `GET /api/documents/other/sections/1` return 404
- [x] `GET /api/documents/search?query=wild animal` includes claims manual section 7 with the line on wild animals, `query=meals receipts` includes manual section 10, and a query that matches nothing returns an empty list
- [x] A test reads every section in each document's contents and checks that, joined together, they give back the whole document, so nothing falls between headings
- [x] The OpenAPI test passes for the new operations, with `query` required
- [x] One live call to the default model through `model()` returns an answer, which proves the model id and the key work. No claim is run
  - Result: the first call was refused with 402. With no output limit set, OpenRouter reserves the model's full 131,072 output tokens, which was more than the key could cover. The model now caps each reply at 8,192 tokens (`MAX_OUTPUT_TOKENS`), which also bounds what one call can cost. With the cap, the call answered "ready" and used 10 reasoning tokens, so low effort is honored. The OpenRouter account shows no purchased credits, so the later live runs may hit the same limit
- [x] `npm run check:python` passes with coverage at 80% or above

## Phase 2: The claim agent looks things up

**Builds:** `agent/claim.py` holds the claim agent, and `agent/main.py` keeps what both agents share. The claim agent's system prompt is now its instructions alone. It gains three tools: `list_documents`, `search_documents` and `read_section`. Each successful `read_section` is posted as a `read` step whose first line names the document and the section. A failed read stays an ordinary `tool_result`. `backend/agent_instructions.md` becomes `backend/instructions/claim.md`, rewritten from the policy wording and the manual. Until phase 5, `get_agent_instructions` keeps serving it as it serves the pilot's instructions today.

**Why now:** the queue agent will hand claims to this agent, so it should be right on its own first. This phase is also the first live test of the new model on real claims.

- [x] A stub-model test on CLM-1001 calls `get_claim`, `get_policy`, `list_customer_claims`, `list_documents`, `read_section` (policy wording 3), `read_section` (claims manual 10), `record_decision` and `pay_claim`. The claim ends decided and paid, and the steps arrive in order, with the two reads posted as `read` steps starting "Policy wording, 3. Trip Delay" and "Claims manual, 10. Meals without receipts"
- [x] A stub-model test reads a section that doesn't exist. The 404 shows as a `tool_result` step, not a `read` step
- [x] A test checks that the system prompt holds the claim instructions and none of the documents: no "## 7. Interpretation notes" and no "| Per-item limit |"
- [x] The test of a blocked payment over $1,000 still passes
- [x] `add_claim_step` accepts the kind `read`
- [x] `backend/instructions/claim.md` covers the order of work from section 4 of the manual, what to look up, the three decisions as section 2 of the manual defines them, the order for working out a payout, how to cite sections, and paying unless the payment is blocked. `grep -n "CLM-" backend/instructions/claim.md` finds nothing
- [x] `grep -rn "data/\|open(\|sqlite" agent --include=*.py --exclude-dir=tests` finds nothing: the agent reads no files and no database
- [x] Live, after `npm run reset` and with `npm run dev` running: `POST /api/claims/CLM-1020/runs` (sunglasses taken by a monkey). The steps show the agent reading the wording's baggage section and the manual's note on wild animals before it records a decision. I'll report the decision
  - Result: the agent read wording sections 1, 5, 9 and 10 and manual sections 5, 6, 7 and 9, then approved $240.00 under "Section 5, Baggage and Personal Effects; Manual 7, Wild animals" (the macaque counts as a wild animal, so no police report was needed) and paid it
- [x] Live: the same on CLM-1001 (a trip delay). It records a decision, and the steps show what it read
  - Result: it read wording sections 1, 3, 9 and 10 and manual sections 5, 6, 7, 9 and 10, then approved $420.00 under "Section 3, Trip Delay; Manual 7, Delay on the way home and Reasonable accommodation" and paid it
- [x] `npm run check:python` passes with coverage at 80% or above

## Phase 3: Failures on a claim put right

**Builds:**

- In the backend: `attempts` on each claim, counted by `start_claim`; the new status `left_for_handler`; and `release_claim`, which takes over from the pilot's in-process `release`. `record_decision` and `start_claim` refuse a claim left for a handler, because neither accepts anything but `in_progress` or `waiting`.
- In the agent: `attempt_claim(claim_id, thread_id)`, which returns the one-line report. The claim agent gets `ModelRetryMiddleware`, `ToolRetryMiddleware` on `httpx` transport errors and `ModelCallLimitMiddleware` (30 calls).
- `start_agent_run` runs `attempt_claim` in the background.

**Why now:** this is the core of "problems are put right automatically", for a single claim. Once one try is safe, the queue agent is a loop over a safe operation.

- [x] `start_claim` adds 1 to `attempts`, and claim responses show it
- [x] `release_claim` on a claim in progress under that thread, on its first try, sets it `waiting` and adds the notice "<problem>, so the claim is back in the queue for another try."
- [x] On its second try it sets it `left_for_handler` and adds the notice "<problem>. That was its second try, so the claim is left for a handler."
- [x] `release_claim` on a decided claim, a waiting claim or a claim under another thread changes nothing and adds no step
- [x] `start_claim` and `record_decision` on a claim left for a handler return 409
- [x] Stub-model test: a claim model that raises makes `attempt_claim` return "CLM-1001: failed (...); back in the queue for another try." without raising, and the claim is `waiting` with `attempts` 1
- [x] Stub-model test: a second failing try returns "CLM-1001: failed twice (...); left for a handler." and the claim is `left_for_handler`
- [x] Stub-model test: a claim agent that ends without a decision is released with "The agent finished without recording a decision"
- [x] Stub-model test: a model that raises once and then answers is retried, and the claim is decided once
- [x] Stub-model test: a claim agent that hits the 30-call limit stops and is released
- [x] Test: a connection error on the first `get_claim` request is retried, and the try carries on
- [x] Test: a repeated `record_decision` or `pay_claim` (as a retry would send) is refused with 409, leaving one decision and one payment
- [x] Tests for each one-line report: paid, waiting for sign-off, declined, referred, and approved but not paid
- [x] With a fake `attempt_claim`, `start_agent_run` returns 202 with a thread id and calls it with the claim and that thread id. It returns 409 for a claim that isn't waiting and 404 for an unknown claim
- [x] `npm run check:python` passes with coverage at 80% or above

## Phase 4: Runs in the backend

**Builds:** the `runs` and `run_claims` tables. Five operations: `list_runs`, `get_run`, `list_run_waiting_claims`, `take_claim` and `update_todos`. Internal functions open, finish and fail a run. `start_queue_run` uses them in phase 6, and here the tests call them directly.

**Why now:** the cap and the to-do list are rules and records. Like the payment block in the pilot, they belong in the backend and can be tested without any agent.

- [x] A run opened with a cap of 2 shows in `get_run` as `running`, with a cap of 2, an empty to-do list, no claims and no summary
- [x] `list_run_waiting_claims` returns all 25 waiting claims, oldest submitted first, each with its `attempts`
- [x] `take_claim` succeeds for CLM-1001 and CLM-1002, and `get_run` lists both. CLM-1003 then gets 409 "This run has reached its cap of 2 claims" and stays waiting
- [x] At the cap, `list_run_waiting_claims` returns nothing, except a claim this run took that went back to waiting after a failure. Taking that claim again succeeds and doesn't count twice
- [x] `take_claim` returns 409 for a claim that isn't waiting or a run that isn't running, and 404 for an unknown claim or run
- [x] `update_todos` replaces the list, and `get_run` returns the items in order with their statuses. An unknown status or empty content returns 422
- [x] Finishing a run records its summary and finish time. Failing one records `failed` and the problem
- [x] `list_runs` returns the runs newest first
- [x] `npm run reset` builds the new tables, and the seeding test still finds only the four files read
- [x] The OpenAPI test passes, and `npm run check:python` passes with coverage at 80% or above

## Phase 5: The queue agent

**Builds:** `agent/queue.py`, which contains:

- `run_queue(run_id)`, with three tools: `list_waiting_claims`, `write_todos` and `work_claim` (which takes the claim, then runs `attempt_claim` on a new thread)
- the check for missed claims, as `after_model` middleware that can send the agent back to the model
- `ModelRetryMiddleware`, and a call limit scaled to the run's cap (4 calls per claim, plus 10)

The queue instructions go in `backend/instructions/queue.md`. `get_agent_instructions` returns both sets, and the instructions page shows them under two headings, with its vitest and Playwright tests updated.

**Why now:** this phase needs the runs from phase 4 and the safe try from phase 3. Stub models cover every new behavior before any live run.

- [x] Cap test: with a cap of 2, the queue agent lists the claims, writes its to-do list, works two claims, ticks them off and writes its summary. Two claims end decided, 23 stay waiting, and `get_run` shows both items `done`
- [x] Fresh helper test: each claim's steps carry their own thread id, and each claim agent's first model call sees only its system prompt and "Decide claim CLM-…", nothing from earlier claims
- [x] A third `work_claim` after the cap returns "CLM-…: not started (This run has reached its cap of 2 claims)." and the claim stays waiting
- [x] Test that a failed claim doesn't stop the run: the first claim's model raises, `work_claim` returns the failure line, the next claim is decided, and the run reaches its summary
- [x] Test that a failed claim is tried again: a claim that fails once is worked again later in the same run and decided on its second try, with `attempts` 2, counting once against the cap
- [x] Test that a claim failing twice is left for a handler: the claim ends `left_for_handler`, the line says so, and the to-do item the agent then writes as `left_for_handler` is stored
- [x] Test of the check for missed claims: with a cap of 2, the stub tries to finish after one claim, and its next model call sees a reminder naming the waiting claims. Once it has worked the second claim, it finishes with no reminder. A run at its cap with nothing left gets no reminder
- [x] After three reminders the run is allowed to finish
- [x] `backend/instructions/queue.md` covers planning, the order, keeping the list up to date, retries, the final check and the summary. `grep -n "CLM-" backend/instructions/*.md` finds nothing
- [x] `GET /api/agent/instructions` returns `queue` and `claim`, and the instructions page shows "Running the queue" and "Working a claim" with no buttons or text boxes
- [x] `npm run check` passes

## Phase 6: Starting a run

**Builds:** `start_queue_run` (`POST /api/runs`), which opens a run and runs `run_queue` in the background. The wrapper records the summary when the run finishes, or the problem when it fails, and releases any claim of the run still in progress. Only one run can be in progress at a time. At startup, the backend marks any run left running as failed and releases claims left in progress. Then the first live run with a cap.

**Why now:** everything a run needs is in place and tested with stubs. This joins the parts together and proves them live through the API, before any dashboard work. That way, trouble with the model is kept apart from trouble with the screens.

- [x] With a fake `run_queue`, `POST /api/runs {"max_claims": 5}` returns 202 with a running run capped at 5, calls the fake with the run id, and leaves the run `finished` with the fake's summary
- [x] `max_claims` 0 returns 422, and a second `POST /api/runs` while a run is in progress returns 409 "A run is already in progress"
- [x] A fake that raises leaves the run `failed` with "The run stopped with an error (...)", and a claim it left in progress is released with a notice
- [x] Startup test: a run left `running` and a claim left `in_progress` become `failed` ("The backend restarted during the run") and released, with the claim's `attempts` kept
- [x] Live, after `npm run reset` and with `npm run dev` running: `POST /api/runs {"max_claims": 5}`. Polling `GET /api/runs/{run_id}` shows the to-do list appear and its items move to in progress and done as the agent works
- [x] Live: the run finishes with a summary. Exactly five claims are no longer waiting, 20 still are, and none are in progress
- [x] Live: each of the five claims has `read` steps. I'll report the decisions, any failures and how they were put right. I won't reset afterwards, so phase 7 can check the screens against this real run
  - Result: the run took about 2.5 minutes. The agent planned five claims, oldest submitted first (CLM-1001, CLM-1008, CLM-1011, CLM-1018, CLM-1010), then "Check for missed claims" and "Write the summary for the handlers", and ticked each one off as it went. CLM-1001 was approved and paid at $420.00. CLM-1008 ($2,240.00) and CLM-1011 ($1,150.00) were approved and wait for sign-off. CLM-1018 was referred, and CLM-1010 was declined under the alcohol exclusion. No claim failed, so nothing needed a second try. Each claim read 10 to 15 sections. 20 claims stayed waiting and none were left in progress. The summary lists the decisions, the total approved ($3,810.00) and the two claims waiting for sign-off
  - Found along the way: stopping `npm run dev` from a background task on Windows left its uvicorn worker running and still holding port 8000, so the first `POST /api/runs` reached the old phase 2 code and got a 404. I stopped the leftover processes and restarted the servers. That was a quirk of how I ran the servers, not of the product
- [x] `npm run check:python` passes with coverage at 80% or above

## Phase 7: The dashboard

**Builds:**

- The queue page: the Run the queue panel, the current run with its to-do list and summary, and the Left for a handler tile and badge.
- The claim page: `read` steps and the What the agent read panel.
- The types, the API client and the labels for the new shapes, with a vitest test for each component.
- Playwright tests that play the agent's part through the API.

**Why now:** the backend and the agents are finished and tested, and phase 6 left a real run on record to check the screens against.

- [x] vitest: with no runs, the queue page shows the form and "No runs yet."
- [x] vitest: a running run shows its to-do items with the chips To do, In progress, Done and Left for a handler, and the button is disabled
- [x] vitest: a finished run shows its summary, and a failed run shows its problem
- [x] vitest: submitting the form posts `{max_claims}`
- [x] vitest: a `read` step shows as Read, followed by the section's name, with its text folded away. What the agent read lists the reads of the current thread only, or "Nothing read yet."
- [x] vitest: the `left_for_handler` badge and tile read "Left for a handler"
- [x] Playwright: after starting CLM-1005 and posting a `read` step through the API, the claim page shows it in the activity and in What the agent read
- [x] Playwright: after starting and releasing CLM-1004 twice through the API, its row reads "Left for a handler" and that tile counts 1
- [x] Playwright MCP, with `npm run dev` on phase 6's data: the queue page shows the last run's to-do list and summary, and a worked claim shows its reads, in both light and dark mode
  - Result: the queue page showed five tiles (20 waiting, 2 waiting for sign-off, 3 decided), the finished run with all seven to-do items Done, and its summary. CLM-1010's page listed the 12 sections the agent read, and the activity showed each Read step folded away. Both modes looked right, the layout held at phone width, and the console had no errors or warnings
- [x] `npm run check` passes

## Phase 8: The harness end to end

**Builds:** no new features. A live run from the dashboard, fixes for anything it turns up, and the documents brought up to date: `docs/SPEC.md` (the manual is in, along with queue runs and the new status, and "Not for now" changes to match), `docs/TECH_STACK.md` (the two entry points, the harness on `create_agent` and LangChain's middleware, and the default model) and `docs/STATUS.md`.

**Why last:** the earlier phases test each part with stubs and through the API. This checks that the team sees what the brief describes.

- [x] After `npm run reset`, with `npm run dev` running, in Playwright MCP: on the queue page, set Claims to work to 5 and click Run the queue. The to-do list appears and its items tick off without a reload, five rows change status, and 20 stay Waiting
- [x] Opening a worked claim shows its steps, including the sections it read, the What the agent read list and the decision
- [x] The run finishes with its summary on the queue page, and no claim is left in progress
- [x] The browser console shows no errors during the run
- [x] If a claim failed during the run, its notices show it was retried or left for a handler. I'll report what happened
  - Result: the run was started from the dashboard with Claims to work set to 5 and took about 3.5 minutes. The to-do list appeared within seconds and ticked off item by item without a reload. One claim really did fail: CLM-1018's first try ended without a decision (the model gave an empty reply), so the claim went back in the queue with a notice. The agent marked its item "(second try)", worked it again after the other claims, and the second try referred it for missing proof of value for the jacket. The other four matched the phase 6 run: CLM-1001 approved and paid at $420.00, CLM-1008 and CLM-1011 approved and waiting for sign-off, and CLM-1010 declined. 20 claims stayed waiting, none were in progress, and the summary named the claim that needed a second try. CLM-1018's page showed both tries in its activity and the nine sections read on the second try. The console had no errors or warnings
- [x] `docs/SPEC.md`, `docs/TECH_STACK.md` and `docs/STATUS.md` describe the product as it now is
- [x] `npm run check` passes: ruff, pyright, pytest with coverage at 80% or above, ESLint, Prettier, tsc, vitest with coverage at 80% or above, and Playwright

---

## Assumptions to confirm

- **Tries count across runs.** A claim that failed once in an earlier run and fails again in this one is left for a handler. The brief says "a claim that fails twice", and doesn't say within one run.
- **A claim decided but not paid isn't retried.** If a try fails after the decision is recorded but before the payment, the claim stays decided, as the brief says ("fails before it is decided"). The one-line report says "not paid", and the queue agent leaves the item for a handler. Nothing in this build pays such a claim by hand.
- **Nothing in this build lets a handler pick up a claim left for a handler.** It shows in the queue with its notices, and `npm run reset` starts the queue over.
- **One queue run at a time.** A second one is refused. A run on one named claim can still start while a queue run is in progress, and the backend's `start_claim` keeps the two from working the same claim.
- **Restarting the backend counts as a failed try** for the claim it interrupted.
- **The queue agent works the oldest claims first.** The brief lets the agent choose the order, and its instructions give it that one principle.

## Not in this build

Working claims in parallel, handlers changing a decision or resolving a claim left for a handler, scoring decisions against `data/evals/`, and anything the later briefs bring (durable state, the swarm, sign-in). The answer key in `data/evals/` stays out of the backend, the agents and their instructions.
