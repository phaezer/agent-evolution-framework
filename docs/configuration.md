# Configuration

## Settings

Settings change what AEF does, so a change is signed like any other decision. `aef config` shows them, and this changes one:

```bash
aef config recall_limit=5
```

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `min_tasks` | 2 | 2 to 50 | How many sessions must show a failure before it counts as recurring |
| `recall_min_score` | 0.3 | 0.1 to 1 | How well a memory must fit before it is shown. Higher means fewer and closer matches |
| `recall_limit` | 3 | 1 to 10 | The most notes an agent gets at the start of a task |

Not sure which value is better? [Replay your past sessions](experiments.md#settings) under both.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `AEF_HOME` | `~/.aef` | The data folder |
| `AEF_PORT` | `5439` | The database port. Read only at the first `aef up` |
| `AEF_ADMIN_DSN` | | The address and login of [your own database server](#your-own-database-server) |
| `AEF_BROWSER` | Your browser | The program that opens the review page. Empty means never open it. Over SSH nothing opens |
| `AEF_EMBEDDER` | A small model | `lexical` uses no model and downloads nothing. Search then matches shared words, not meaning |
| `AEF_MODEL_CACHE` | `~/.cache/aef-models` | Where the search model is kept |
| `AEF_PI_SESSIONS` | `~/.pi/agent/sessions` | Where Pi's sessions are |
| `AEF_CLAUDE_SESSIONS` | `~/.claude/projects` | Where Claude Code's sessions are |
| `AEF_CLAUDE_BIN` | `claude` | The Claude Code program |
| `AEF_OPENCODE_DATA` | `~/.local/share/opencode` | Where OpenCode's database and older `storage/` folder are. Follows `XDG_DATA_HOME` |
| `AEF_COPILOT_CHAT_USER` | VS Code's `Code/User` folder (`~/Library/Application Support/Code/User` on macOS, `$XDG_CONFIG_HOME/Code/User` on Linux, `%APPDATA%\Code\User` on Windows) | VS Code user-data folder containing Copilot Chat sessions. Stable and Insiders are searched by default |
| `AEF_BIN` | Found by itself | The `aef` program that the Pi extension starts |
| `AEF_TRIAL_MODEL` | | The model for `aef skill test` and `aef experiment skill` when `--model` is left out |
| `AEF_TRIAL_IMAGE` | `python:3.12-slim` | The Docker image for skill tests and Python MCP servers |
| `AEF_NODE_IMAGE` | `node:22-slim` | The Docker image for npm MCP servers |
| `AEF_LOG` | | `INFO` prints one JSON line per operation to the terminal's error output |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | | Where to send OpenTelemetry traces. Without it, none are sent |

## Your own database server

AEF normally runs PostgreSQL in Docker. To use another server, it needs the [pgvector](https://github.com/pgvector/pgvector) extension and a login that may create databases, roles and extensions. Use `aef init` in place of `aef up`:

```bash
export AEF_ADMIN_DSN="host=db.example port=5432 user=postgres password=... dbname=postgres"
aef init
aef key
```

`aef key` and `aef demo` need the variable too. Other commands use the logins that `aef init` made.

Skill tests, MCP servers and methods still need Docker.

## The data folder

| In `~/.aef` | Holds |
|---|---|
| `owner.key.json` | Your signing key, encrypted |
| `settings.json`, `admin.env` | Database logins |
| `mcp-secrets.json` | Secrets for MCP servers, readable by any program that runs as you |
| `repository` | The git history of proposals, experiments and decisions |

Do not edit these files. `aef verify` reports changes to the decisions and the git history.
