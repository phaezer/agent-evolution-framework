# MCP tools

These are the tools your agent gets from AEF. [Pi's extension](getting-started.md#connect-your-agent) connects them by itself. Other clients start them with `aef mcp`, over stdio.

No tool can approve, reject, revoke or change settings. That is on purpose: a tool an agent can call is not human approval. "Files a proposal" means that it waits for [your decision](review.md).

In the tables, `?` marks an input that may be left out. `evidence` is a list of failure ids such as `E-...`, from `review_past_failures`.

## Sessions and failures

| Tool | Input | What it returns or does |
|---|---|---|
| `reflect_on_session` | `session` (`host:id`) | Full reflection |
| `identify_capability_gap` | none | Failures in two or more sessions |
| `review_past_failures` | `signature?`, `limit?` | Evidence with file and line |
| `identify_reusable_knowledge` | none | Failed calls with the changed call that worked |
| `evaluate_approach` | `first`, `second` | Observed failure rates |

## Improvements

| Tool | Input | What it returns or does |
|---|---|---|
| `propose_improvement` | `signature` | Files the rules' own proposal |
| `create_improvement_proposal` | `title`, `solution`, `benefit`, `evidence` | Files the agent's proposal |
| `list_improvement_proposals` | `status?` | Proposals |
| `prioritize_improvements` | none | Waiting improvements, ranked |
| `compare_improvement_versions` | `proposal` | What changed per version |
| `evaluate_improvement` | `proposal?` | Sessions before and after an approved change |

## Memory

| Tool | Input | What it returns or does |
|---|---|---|
| `search_experiences` | `query`, `category?`, `host?`, `signature?`, `limit?` | Memories with score and trust |
| `store_experience` | `title`, `lesson`, `evidence` | An unreviewed note |
| `update_knowledge` | `title`, `statement`, `evidence`, `replaces?` | Files a proposal |
| `identify_contradictions` | none | Pairs that repeat or clash |
| `consolidate_memories` | `memories`, `title`, `statement` | Files a proposal |
| `prune_memory` | `memories`, `reason` | Files a proposal |

## Skills

| Tool | Input | What it returns or does |
|---|---|---|
| `list_skills` | none | Skills in use and drafts |
| `search_skills` | `query`, `limit?` | Skills made here and installed ones |
| `read_skill` | `name`, `version?` | Text, tests, results, history, whether a test is running |
| `create_skill` | `text`, `tests`, `reason`, `evidence`, `dependencies?` | Files a draft |
| `modify_skill` | `text`, `reason`, `tests?`, `evidence?`, `dependencies?` | Files a draft |
| `test_skill` | `proposal`, `model`, `repeats?` (1 or 2) | Starts a test, costs model usage |
| `version_skill` | `name`, `first`, `second` | Changed lines and results |
| `rollback_skill` | `name`, `version`, `reason` | Files a proposal |
| `deprecate_skill` | `name`, `reason` | Files a proposal |

## MCP servers

| Tool | Input | What it returns or does |
|---|---|---|
| `discover_mcp` | `query` | Servers in the public registry |
| `evaluate_mcp` | `registry`, `identifier`, `version?` | Facts, concerns and known holes |
| `propose_mcp_installation` | `name`, `registry`, `identifier`, `calls`, `reason`, `alternatives`, `version?`, `permissions?`, `arguments?`, `evidence?` | Files a proposal |
| `create_mcp_server` | `name`, `code`, `calls`, `why_not_existing`, `requirements?`, `permissions?`, `arguments?` | Keeps a draft |
| `test_mcp_server` | `name`, `calls?` | Starts a test, or returns its result. `calls` corrects wrong test calls |
| `propose_mcp_registration` | `name`, `reason`, `hosts`, `evidence?` | Files a proposal |
| `remove_mcp` | `name`, `reason` | Files a proposal |

## Experiments and methods

| Tool | Input | What it returns or does |
|---|---|---|
| `propose_benchmark` | `skill`, `tests`, `reason` | Files a proposal |
| `compare_skill_candidates` | `skill`, `candidates`, `model`, `repeats?` | Starts an experiment, costs model usage |
| `compare_settings` | `candidates` | The result of replaying past sessions, free |
| `propose_history` | `reason` | Files a proposal |
| `compare_methods` | `slot`, `candidates` | The result of trying methods in containers, free |
| `list_experiments` | `experiment?` | Finished experiments, or one in full |
| `promote_candidate` | `experiment`, `candidate`, `reason`, `evidence?` | Files a proposal |
