# MCP tools

Start with `aef mcp` (stdio). Sixteen tools, all working. None can approve, reject, revoke, delete or change settings.

| Tool | Input | Returns |
|---|---|---|
| `reflect_on_session` | `session` (`host:id`) | Full reflection |
| `identify_capability_gap` | none | Failures in two or more sessions |
| `review_past_failures` | `signature?`, `limit?` | Evidence with file and line |
| `identify_reusable_knowledge` | none | Failed calls with the changed call that worked |
| `evaluate_approach` | `first`, `second` | Observed failure rates |
| `propose_improvement` | `signature` | Files the rules' own proposal |
| `create_improvement_proposal` | `title`, `solution`, `benefit`, `evidence` | Files the agent's proposal |
| `list_improvement_proposals` | `status?` | Proposals |
| `prioritize_improvements` | none | Waiting improvements, ranked |
| `compare_improvement_versions` | `proposal` | What changed per version |
| `search_experiences` | `query`, `category?`, `host?`, `signature?`, `limit?` | Memories with score and trust |
| `store_experience` | `title`, `lesson`, `evidence` | An unreviewed note |
| `update_knowledge` | `title`, `statement`, `evidence`, `replaces?` | Files a proposal |
| `identify_contradictions` | none | Pairs that repeat or clash |
| `consolidate_memories` | `memories`, `title`, `statement` | Files a proposal |
| `prune_memory` | `memories`, `reason` | Files a proposal |

Left out: `approve_improvement` and `reject_improvement` (see [governance](governance.md)), and `evaluate_improvement`, which needs something built to evaluate. That starts in Phase 2.
