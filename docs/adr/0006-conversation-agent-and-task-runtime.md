# ADR-0006: Conversation Agent, Quant Developer, and File-Backed Task Runtime

- Status: Accepted
- Date: 2026-11-28
- Deciders: User + Agent Architecture

## Context

The existing Root/Financial Analyst agents can answer questions and execute code, but there is no persistent conversation surface, no separation between PnL interpretation and code production, and no way to run approved work on a schedule. ADR-0005 left cross-role state management unresolved.

The project is experimental and prioritizes fast iteration with minimal infrastructure. It must be possible to choose Gemini/Vertex models or a local Unsloth OpenAI-compatible server for any role.

## Decision

Introduce a **Conversation Agent** as the only direct user interface. The existing Root agent remains a callable analysis flow behind it. Add a **Quant Developer Agent** responsible for drafting Python, sandbox verification, artifacts, and allowlisted data tools; the Financial Analyst keeps PnL/news investigation.

Runnable work has exactly two kinds:

- `code_job`: deterministic Python with frozen parameters.
- `agent_flow`: an agent run with a fixed prompt template and allowlisted tools.

Every recurring item follows this lifecycle:

1. Draft a job or flow.
2. Verify code jobs by executing them on a bounded historical sample in the sandbox; verify agent flows with a bounded sample run using only their allowlisted tools.
3. Show the artifacts/preview and cost limits to the user.
4. Only after explicit approval, freeze an immutable definition version.
5. Create a Task that references that version plus parameters.
6. Run from cron with IANA timezone, skip missed runs, skip overlaps, and bounded retries.

Scheduling is cron-only. State lives in local JSON files under `data/` with no database, broker, queue, or web framework. A single always-on localhost daemon contains an internal cron loop and a minimal stdlib `http.server` API; a thin CLI handles chat and task control.

Conversation history is stored as a whole pydantic-ai `Conversation` via `ConversationTypeAdapter` and resumed with `agent.run(conversation=...)`. Delegations are async tool calls that pass `ctx.usage` and the parent `UsageLimits` through so one budget governs the whole thread.

Models are selected per role from `AppConfig.providers.roles`, with a CLI `--provider`/`--model` override for experiments. Gemini uses `GoogleCloudProvider(project, location)` and bare model names. Unsloth uses `OpenAIChatModel` against `/v1/chat/completions`, an `UNSLOTH_STUDIO_AUTH_TOKEN` environment variable, a local model profile that disables multiple system prompts, and `ToolOutput` for structured replies. A local smoke check runs before CLI use of `--provider unsloth`; there is no silent fallback to Gemini.

## Consequences

### Positive

- Persistent conversations and Tasks without new infrastructure.
- Requirements, definitions, and run attempts are versioned and inspectable as files.
- Unverified code cannot become recurring work.
- Cost/usage budgets flow through nested agent calls.
- Local and hosted models are interchangeable with explicit attribution of which ran.

### Negative

- Local JSON state is single-user and not transactional under multiple writers.
- The daemon must stay running for cron to fire.
- Local model capability limits require smoke testing and may reject some structured output modes.
- Rollback is manual: repoint a Task to an older definition version.

## Alternatives Considered

- SQLite state: rejected for the experimental phase to minimize setup and inspection friction.
- Event triggers and one-shot workflows: deferred; cron plus manual Tasks covers the requested cases.
- Replacing the Root agent: rejected; it is retained as a callable flow.
- `OpenAIResponsesModel` for Unsloth: deferred until pydantic-ai compatibility is verified.
