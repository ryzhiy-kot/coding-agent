# coding-agent

Financial analyst agent with code execution, integrated with pydantic_ai and Google Vertex AI.

## Architecture

- **Conversation Agent**: User-facing agent that owns history, clarifies intent, and manages Tasks
- **Root Agent**: Orchestrator that routes requests to specialists; retained as a callable analysis flow
- **Quant Developer Agent**: Drafts and verifies deterministic Python jobs and artifacts
- **Task Runtime**: File-backed Drafts, Definitions, Tasks, cron scheduling, and attempt records
- **Financial Analyst Agent**: Specialized subagent for PnL investigation with cost/token awareness
- **Tool-First Access**: Data retrieved via typed tools, large results go to artifacts
- **Guardrailed BigQuery**: Dry-run, caps, templates, no SELECT *
- **Sandboxed Code Execution**: Isolated Python runtime for analysis and visualizations
- **Artifact-First**: Results stored outside LLM context, only previews/URIs returned

## Documentation

- [Context/Glossary](CONTEXT.md)
- [ADRs](docs/adr/)
  - [0001 - Tool-First Access with Artifact Materialization](docs/adr/0001-tool-first-artifact-model.md)
  - [0002 - Guardrailed BigQuery Access](docs/adr/0002-guardrailed-bq-access.md)
  - [0003 - Sandboxed Python Code Execution](docs/adr/0003-sandboxed-code-execution.md)
  - [0004 - Root Agent + Financial Analyst Subagent](docs/adr/0004-root-plus-financial-analyst-subagent.md)
  - [0005 - Research Team Orchestration](docs/adr/0005-research-team-orchestration.md)
  - [0006 - Conversation Agent, Quant Developer, and File-Backed Task Runtime](docs/adr/0006-conversation-agent-and-task-runtime.md)

## Setup

```bash
uv sync
```

## Usage

```bash
uv run coding-agent chat --conversation-id daily
uv run coding-agent --state-dir data daemon --port 8765
uv run coding-agent task list
uv run coding-agent provider check --role conversation
```

Use `--provider gemini|unsloth` and `--model MODEL` for experiments. For Unsloth, set
`UNSLOTH_STUDIO_AUTH_TOKEN` in the environment; the token is never stored in config.

State is file-based under `data/`: conversations, drafts, frozen definition versions,
Tasks with attempts, and artifacts. A Task references a Definition version plus parameters;
recurring jobs run only after a draft is verified and explicitly approved.

## Handoff & Tool Wiring

- Root agent has `delegate_to_financial_analyst` tool to route PnL/exposure/news/attribution queries
- Financial analyst is wired with domain tools: `get_pnl_daily_summary`, `get_attribution_breakdown`, `get_exposures`, `search_news`, `bq_safe_query`, `get_artifact_metadata`, `execute_python`
- Tools enforce artifact-first pattern and guardrails (dry-run, caps, previews)

## Local Sandboxed Execution
- `execute_python` runs locally with import restrictions (no pip install, no subprocess/socket)
- Allowed imports configured in SandboxConfig; blocked list enforced
- Artifacts (png/html/csv/parquet/json) collected from run dir
- In-house APIs (this repo) available via PYTHONPATH - can import `coding_agent.*` modules
- Skills support for discoverable workflows

## Research Team Orchestration
- Manager pattern: clarify business problem, assess feasibility (data/sources/modules), plan, delegate
- Roles: Coding/Financial Analyst, Fact Checker/Reviewer, Report Writer
- Capability discovery tools to check data sources, sandbox modules, APIs
- Skills-based loading supported via pydantic_ai patterns

## Agent Instructions
- Financial analyst plugged with all tools and coder instructions (clarify, feasibility check, artifact-first, in-house APIs)
- Root agent wired with delegation and capability discovery

## Research Pipeline
- Root orchestrator: NO code execution, only clarification/feasibility/delegation/communication
- Pipeline: clarify -> assess feasibility -> delegate to coder/analyst -> fact check -> report write
- Subagents: Financial Analyst/Coder (can execute code), Fact Checker, Report Writer

## Feedback Loop
- Root orchestrator controls feedback loop
- Fact checker can reject with specific issues (incorrect/inconsistent/insufficient)
- Financial Analyst must rectify and resubmit until approved
- Report writer only after approval
