# Memory

AEF keeps four categories of memory. Only facts you approved count as trusted.

| Category | Holds | Trusted |
|---|---|---|
| Experience | One summary per session, and notes the agent stored | No |
| Capability | Problems that recur | No, but backed by evidence |
| Skill | Name and description of skills found on your computer | No |
| Knowledge | Facts you approved | Yes, while the signed decision stands |

Every memory keeps who wrote it (`rules`, `agent` or `host`), evidence ids and confidence. Changed text becomes a new version under the same key, and the old one stays.

## How memories are used

- **Search** (`search_experiences`, `aef search`) uses meaning plus filters for category, host and signature. It also returns notes the agent wrote, marked `trusted: false`. Matches that score below `recall_min_score` are left out.
- **Recall** runs in Pi each time you send a prompt, without anyone asking for it, so it is strict. It returns only knowledge you signed and fixed sentences about problems that recur. Log text and unsigned text from the agent are never included. It returns nothing when no memory fits well enough, or when the prompt is shorter than 12 characters. The [settings](configuration.md#settings) `recall_min_score` and `recall_limit` control this, and an approved [method](methods.md) can choose which problems to warn about.

## Keeping it clean

The tool `identify_contradictions` compares the agent's notes and approved knowledge. It lists two kinds of pairs: those that say the same (similarity 0.92 or more), and those that may disagree (0.6 or more, with a negation or an opposite word). It changes nothing.

Merging and removing memories are proposals. After you approve one, the old memories are hidden, not deleted, so revoking brings them back. A merge also adds its new statement as approved knowledge.

## Database tables

For people who read the code. AEF uses two database logins. The agent login does the daily work. The owner login opens only with your key, and is the only one that can add decisions.

| Table | Agent login may | Notes |
|---|---|---|
| `sessions` | read, add, update | Counts and the latest reflection, rebuilt from the session files |
| `evidence` | read, add, set `recovered` | The id comes from the host's call id |
| `memories` | read, add | `vector(384)` |
| `proposals` | read, add | One row per version, with a content hash |
| `decisions` | read | Only the owner login adds rows |
| `audit` | read, add | Each row holds the hash of the one before |
| `trials` | read, add | Results of skill tests |
| `mcp_builds`, `mcp_calls` | read, add | Server tests, and calls to servers in use |
| `experiments` | read, add | Finished [experiments](experiments.md) |

Migrations are numbered SQL files in `aef/core/memory/migrations`. `aef up` and `aef init` apply new ones and note them in `schema_version`. Never edit one that was applied.

Search compares every memory and has no index. If it gets slow with very many memories, add an HNSW index.
