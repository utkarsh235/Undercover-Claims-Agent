# UnderCover

Before changing the product, read `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and `docs/STATUS.md`.

- `backend/`, `agent/`, `dashboard/`, `e2e/`: the product
- `evals/`: scores the agent's decisions. Only this folder may read `data/evals/`
- `npm run check` must pass before a commit
