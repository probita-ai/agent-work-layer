# Roadmap

AWL is at spec v0.4 (packages 0.10). The goal is a small format that many agent frameworks can share. Items marked **help wanted** are good places to start.

## Done

- **MCP gateway** — `awl-desk gateway` enforces an order's `tools` and `budget` at every tool call and logs each call as evidence (SPEC.md §9.1).
- **Authenticated actor** — `awl-desk serve` runs one desk over HTTP that takes each request's actor from its credential, through a pluggable `authenticate` hook (SPEC.md §10.1).
- **Delegation Pass** — the desk signs an order's tools, budget and deadline into a short-lived JWT that gateways and other systems verify without the desk, with narrowing checked across sub-orders (SPEC.md §10.2).
- **Continuation** — `continues` links a reissued order to the finished one it picks up from, so a job's chain of orders is its full history (SPEC.md §4.5).
- **Staged tools** — the gateway holds an order's `staged` tool calls until the manager approves the report, then runs exactly the effects the report listed, or only those the manager chose, filling in references to earlier effects' results (SPEC.md §4.6).
- **Progress events** — a worker posts notes while it works; managers following the order see them (SPEC.md §6.2).
- **Track records** — a desk counts what happened to each worker's orders (SPEC.md §6.3).
- **Reports checked against the gateway** — the gateway records what it measured on the desk, and reports that cite calls it never logged or claim less cost or fewer tools than it counted are rejected (R17–R19, SPEC.md §7.3).
- **A2A binding** — orders, reports and reviews as A2A data parts, one A2A task per order, with `agent-work-layer/a2a` and a runnable example (SPEC.md §9.2).
- **Database stores** — `SqliteStore` on Node's built-in `node:sqlite`, and `PostgresStore`, which takes the PostgreSQL client you already use, so the package adds no driver.
- **A2A in Python** — `agent_work_layer.a2a` in the Python package: the same parts, review checks, state mapping and Agent Card entry as `agent-work-layer/a2a`, and `task_actions`, which runs `recordTask`'s checks and returns the actions for the caller to apply.
- **Conformance vectors** — JSON documents with the findings each check must report, at least one passing and one failing per rule, in [`conformance/`](conformance/). The TypeScript and Python validators both pass them.

## Implementations

- Python SDK: models, validation and the A2A binding are in [`python/`](python/). The desk and an MCP server in Python. *help wanted*
- Database stores: Redis. *help wanted*

## Integrations

- Adapters for popular agent frameworks (manager hires worker through AWL). *help wanted*
- Dashboard: orders, costs, approvals, progress and per-agent track records.

## Later

- Spec v1.0 once at least two independent implementations pass the conformance vectors.

Have an idea that isn't here? Open an issue.
