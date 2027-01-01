# Architecture

```mermaid
flowchart LR
  subgraph Hosts
    Pi[Pi sessions]
    CC[Claude Code sessions]
    OC[OpenCode sessions]
  end
  Pi --> AD[Adapters]
  CC --> AD
  OC --> AD
  AD --> RE[Reflection<br>pure functions]
  RE --> S[Service]
  S <--> DB[(PostgreSQL<br>pgvector)]
  S <--> G[(Git record)]
  MCP[MCP server<br>read, note, propose] --> S
  UI[Review page and terminal<br>decide with passphrase or passkey] --> S
  Agent --> MCP
  Owner --> UI
```

| Part | Where | Job |
|---|---|---|
| Adapters | `aef/adapters` | Turn a host's log into one shared `Session` shape |
| Reflection | `aef/core/reflection` | Name failures, count them across sessions, draft proposals |
| Memory | `aef/core/memory` | Embeddings, duplicates, contradictions, schema |
| Evaluation | `aef/core/evaluation` | Measure sessions, judge experiments by fixed rules, replay settings |
| Governance | `aef/core/governance` | Owner key, signed decisions, allowed moves |
| Service | `aef/service.py` | The only part that touches the database and git |
| MCP servers | `aef/acquire.py`, `aef/workshop.py`, `aef/servers.py`, `aef/relay.py` | Find, build and test, sign, and stand guard while one runs |
| Methods | `aef/core/meta`, `aef/methods.py`, `aef/runner.py` | Questions from past sessions, judging, and running replaceable choices in containers |
| Experiments | `aef/experiments.py` | Run, archive and promote candidates |
| Git record | `aef/repository.py` | A branch per proposal and per experiment, signed decisions on `main` |
| Surfaces | `aef/mcp`, `aef/api`, `aef/cli.py` | Agent, page, terminal |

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

- **Trust is computed, not stored.** There is no `approved` column. Status comes from replaying signed decisions on every read, so editing the database cannot approve anything.
- **Effects follow from decisions.** Approved knowledge, hidden memories and settings are all worked out from the signed chain. Revoking a decision undoes its effect.
- **Rules, not a model, decide.** A model may add notes and proposals in its own words. Those are labelled and never enter a prompt by themselves.
