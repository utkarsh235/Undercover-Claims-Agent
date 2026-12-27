# Code standards

1. Keep it simple, do not overcomplicate.
2. Comments only when necessary.
3. Be concise: a short README and no emojis.
4. IMPORTANT: avoid overly defensive code. Handle exceptions only when necessary.
5. Use uv: ALWAYS `uv run`, NEVER `python3`.
6. TypeScript: strict mode, never `any`.

## Production practices

These hold the code to production standards without breaking the rules above. The linters enforce what they can.

### Structure

- One module per resource. The backend has a router each for `claims`, `runs` and `reference`, and `backend/main.py` only builds the app.
- Never name a module after a standard library module, such as `queue`, `json` or `logging`. Ruff's `A` rules catch it.
- Code that changes data owns its rules. Each rule lives in one function that every caller goes through, such as `release` for a failed try and `pay` for a payment.

### Data

- Every connection enforces foreign keys and uses write-ahead logging with a busy timeout, so the dashboard can read while an agent writes.
- Change a status with a guarded write: `UPDATE ... WHERE status = 'expected'`, then check the row count. Never read, check in Python, then write, because two requests can race between the read and the write.
- Let the database hold an invariant where it can: a primary key stops a second payment, and a partial unique index allows only one running run. Turn the database's refusal into a 409 with a plain message, never a 500.
- Put a transaction (`with db:`) around every write that must happen together.
- Store times in UTC as ISO 8601. Ruff's `DTZ` rules catch a time without a timezone.
- Pass values as SQL parameters, never in an f-string. The one exception is a fixed name, such as a table name in a test, marked `# noqa: S608` with the reason.

### Errors and logging

- Log with `logging.getLogger(__name__)`, never `print`, and pass values as arguments (`logger.info("Run %s", run_id)`), never in an f-string. Ruff's `G` and `LOG` rules catch it.
- Catch a broad exception only at the edge of a unit of work that must not take others down: one try of a claim (`claim_agent.attempt`) and one run (`runs.work_queue`). There, log it with `logger.exception`, so the traceback is kept, and record what went wrong where the team can see it.
- A background task never raises into the server. It records how it ended.
- After a restart, put right anything the restart cut off (`runs.recover`). Never leave work stuck in progress.
- Error messages say what went wrong and what to do, such as "OPENROUTER_API_KEY is not set: add it to .env".

### Configuration

- Settings come from the environment, with a working default for development: `UNDERCOVER_DB`, `UNDERCOVER_BACKEND_URL`, `UNDERCOVER_LOG_LEVEL`, `MODEL_NAME` and `OPENROUTER_API_KEY`. Never hard-code a host or a secret.
- `.env` is for development. A variable set in the real environment wins over `.env`.
- Secrets never appear in logs, steps or error messages.

### APIs

- Every operation has an `operation_id`, a one-line docstring and only required inputs, and a test checks all three.
- Refusals are 409 with a plain message, unknown ids are 404, and bad input is 422.
- `GET /api/health` checks the database too, so it fails when the backend can't work.

### Agents

- Retry each kind of failure once, in one place: model calls in `retry_model_calls`, backend connections in `ToolRetryMiddleware`. The model client itself does not retry.
- Every model call has a timeout and an output cap, and every agent run has a model-call limit.
- Reuse one HTTP client, so connections are pooled.
- Rules that must hold whatever the model does, such as the payment block, the cap on a run and the two tries, live in the backend, not in a prompt.

### Dashboard

- Polling never overlaps, and a reply that arrives after the page has moved on is dropped (`usePoll`).
- Key a page by the id it shows, so moving to another record starts from a clean state.
- An error boundary keeps one page's rendering error from blanking the dashboard.
- Read an error reply defensively: a proxy can answer with HTML, not JSON.

### Tests and tooling

- Every change comes with tests, and a fix comes with a test that would have caught the bug.
- Test the guarantee, not just the happy path: a race refused, a failure logged with its traceback, a restart recovered.
- A fixture that a test needs only for its side effects goes in `@pytest.mark.usefixtures`, not in the test's arguments.
- `npm run check` must pass before a commit. Thresholds and rules only ever get stricter, and every `noqa` says why.
