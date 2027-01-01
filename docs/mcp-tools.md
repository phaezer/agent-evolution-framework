# MCP tools

Start with `aef mcp` (stdio). Thirty-two tools, all working. None can approve, reject, revoke, delete or change settings.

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
| `list_skills` | none | Skills in use and drafts |
| `search_skills` | `query`, `limit?` | Skills made here and installed ones |
| `read_skill` | `name`, `version?` | Text, tests, results, history, whether a test is running |
| `create_skill` | `text`, `tests`, `reason`, `evidence`, `dependencies?` | Files a draft |
| `modify_skill` | `text`, `reason`, `tests?`, `evidence?`, `dependencies?` | Files a draft |
| `test_skill` | `proposal`, `model`, `repeats?` (1 or 2) | Starts a test, costs model usage |
| `version_skill` | `name`, `first`, `second` | Changed lines and results |
| `rollback_skill` | `name`, `version`, `reason` | Files a proposal |
| `deprecate_skill` | `name`, `reason` | Files a proposal |
| `discover_mcp` | `query` | Servers in the public registry |
| `evaluate_mcp` | `registry`, `identifier`, `version?` | Facts, concerns and known holes |
| `propose_mcp_installation` | `name`, `registry`, `identifier`, `calls`, `reason`, `alternatives`, `version?`, `permissions?`, `arguments?`, `evidence?` | Files a proposal |
| `create_mcp_server` | `name`, `code`, `calls`, `why_not_existing`, `requirements?`, `permissions?`, `arguments?` | Keeps a draft |
| `test_mcp_server` | `name`, `calls` (optional) | Starts a test, or returns its result. `calls` corrects wrong test calls |
| `propose_mcp_registration` | `name`, `reason`, `hosts`, `evidence?` | Files a proposal |
| `remove_mcp` | `name`, `reason` | Files a proposal |
| `evaluate_improvement` | `proposal?` | Reads: sessions before and after a change |
| `propose_benchmark` | `skill`, `tests`, `reason` | Files a proposal |
| `compare_skill_candidates` | `skill`, `candidates`, `model`, `repeats?` | Runs containers, costs model usage |
| `compare_settings` | `candidates` | Replays past sessions, free |
| `propose_history` | `reason` | Files a proposal |
| `compare_methods` | `slot`, `candidates` | Runs containers, free |
| `list_experiments` | `experiment?` | Reads |
| `promote_candidate` | `experiment`, `candidate`, `reason`, `evidence?` | Files a proposal |

Left out: `approve_improvement` and `reject_improvement` (see [governance](governance.md)).
