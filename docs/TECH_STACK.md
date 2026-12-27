# Tech stack

- `backend/`: FastAPI and SQLite, with a router for each resource. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount.
- `agent/`: LangChain's `create_agent` on OpenRouter, with two entry points: `queue_agent.run(run_id)`, which works a run of the queue, and `claim_agent.attempt(claim_id, thread_id)`, which gives one claim one try. The harness is our own tools (the to-do list, the subagent tool `work_claim` and the lookups in the policy wording and the claims manual) plus LangChain's own middleware (`ModelRetryMiddleware`, `ToolRetryMiddleware`, `ModelCallLimitMiddleware` and an `after_model` check for missed claims), with no other agent framework. It reaches claims, documents and its instructions only through the backend's API. It uses `deepseek/deepseek-v4.1-flash` with low reasoning effort by default, or the model in the environment variable `MODEL_NAME` if set, such as `openrouter/free`.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `evals/`: scores the agent's decisions against the handlers'.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in `.env`.
