# Architecture

For people who read or change the code. AEF reads logs through adapters, finds patterns with fixed rules, and keeps everything behind one service that checks your signatures.

```mermaid
flowchart LR
  subgraph Hosts
    Pi[Pi sessions]
    CC[Claude Code sessions]
    OC[OpenCode sessions]
    VS[VS Code Copilot Chat sessions]
  end
  Pi --> AD[Adapters]
  CC --> AD
  OC --> AD
  VS --> AD
  AD --> RE[Reflection<br>pure functions]
  RE --> S[Service]
  S <--> DB[(PostgreSQL<br>pgvector)]
  S <--> G[(Git record)]
  MCP[MCP server<br>read, note, propose, test] --> S
  UI[Review page and terminal<br>decide with passphrase or passkey] --> S
  Agent --> MCP
  Owner --> UI
```

| Part | Where | Job |
|---|---|---|
| Adapters | `aef/adapters` | Turn a host's log into one shared `Session` shape |
| Reflection | `aef/core/reflection` | Name failures, count them across sessions, draft [proposals](reflection.md) |
| Memory | `aef/core/memory` | Embeddings, duplicates, contradictions, schema |
| Evaluation | `aef/core/evaluation` | Measure sessions, judge experiments by fixed rules, replay settings |
| Governance | `aef/core/governance` | Owner key, signed decisions, allowed moves |
| Service | `aef/service.py`, `aef/skills.py` | The one entry point for every surface. It checks signatures and reads and writes the stored data. Skills, MCP servers, experiments and methods are parts of it |
| MCP servers | `aef/acquire.py`, `aef/workshop.py`, `aef/source.py`, `aef/servers.py`, `aef/relay.py` | Find, build and test, sign, and stand guard while one runs |
| Methods | `aef/core/meta`, `aef/methods.py`, `aef/runner.py` | Questions from past sessions, judging, and running replaceable choices in containers |
| Experiments | `aef/experiments.py` | Run, archive and promote candidates |
| Database | `aef/database.py`, `aef/container.py` | Logins, tables and permissions, and the Docker container |
| Git record | `aef/repository.py` | A branch per proposal and per experiment, signed decisions on `main` |
| Surfaces | `aef/mcp`, `aef/api`, `aef/tui.py`, `aef/cli.py` | Agent, page, terminal view, commands |
| Shared wording | `aef/view.py` | What the page and the terminal view say, so they cannot differ |

The core imports no adapter and no host. Reflection uses no clock, database or model, so the same evidence always gives the same result.

## From failure to note

```mermaid
sequenceDiagram
  participant P as Pi
  participant A as AEF
  participant O as Owner
  P->>A: session 1 ends, a command was missing
  A->>A: one session: reported, nothing proposed
  P->>A: session 2 ends, same command missing
  A->>A: two sessions: proposal filed on its own git branch
  P->>A: session 3 starts with a prompt that fits
  A-->>P: note: seen before, not reviewed
  O->>A: opens the page, reads the proof, signs
  A->>A: decision added to the database and to git
```

## Choices that shape the rest

- **Trust is computed, not stored.** The database has no `approved` column. Status comes from replaying signed decisions on every read, so editing the database cannot approve anything.
- **Effects follow from decisions.** Approved knowledge, hidden memories and settings are all worked out from the signed chain. Revoking a decision undoes its effect.
- **Rules, not a model, decide.** A model may add notes and proposals in its own words. Those are labelled, and AEF never adds them to a prompt unless you approved them.
