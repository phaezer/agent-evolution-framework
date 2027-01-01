# Memory and schema

| Category | Holds | Trusted |
|---|---|---|
| Experience | One summary per session, and notes the agent stored | No |
| Capability | Problems that recur | No, but backed by evidence |
| Skill | Skills found on the host, name and description | No |
| Knowledge | Facts you approved | Yes, while the signed decision stands |

Every memory keeps its origin (`rules`, `agent` or `host`), evidence ids and confidence. Changed text becomes a new version under the same key, and the old one stays.

## Two ways out

- **Search** (`search_experiences`, `aef search`) uses meaning plus filters for category, host and signature. It returns notes the agent wrote too, marked `trusted: false`.
- **Recall** runs before a task by itself, so it is strict. It returns only signed knowledge and fixed sentences about problems that recur. Log text and agent-written text never get in. Under the score `recall_min_score` it returns nothing.

## Keeping it clean

`identify_contradictions` lists pairs that repeat (similarity 0.92 or more) or point opposite ways (0.6 or more, with a negation or opposite word). It suggests, you decide. Merging and pruning are proposals. Approved ones hide memories without deleting them, so revoking brings them back.

## Tables

| Table | Agent login may | Notes |
|---|---|---|
| `sessions` | read, add, update | Counts and the latest reflection, rebuilt from the session files |
| `evidence` | read, add, set `recovered` | The id comes from the host's call id |
| `memories` | read, add | `vector(384)` |
| `proposals` | read, add | One row per version, with a content hash |
| `decisions` | read | Only the owner login adds rows |
| `audit` | read, add | Each row holds the hash of the one before |

Migrations are numbered SQL files in `aef/core/memory/migrations`. `aef init` applies new ones and notes them in `schema_version`. Never edit one that was applied.

Search compares every vector. That is fast for tens of thousands of memories. Add an HNSW index when it is not.
