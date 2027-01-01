# Agent Evolution Framework (AEF), Phase 1

AEF reads what your coding agent really did and finds the failures that keep coming back, each with the log lines that prove it. It proposes a fix only when the same failure shows up in two or more separate sessions, and only you can approve one.

It reads Pi and Claude Code sessions. Nothing is installed, changed or approved for you. Everything stays on this machine.

## Start

You need Docker, [uv](https://docs.astral.sh/uv/) and git, on macOS or Linux.

```bash
make up              # database on 127.0.0.1:5439, data in ~/.aef
uv run aef key       # choose your passphrase, do this before anything else
uv run aef ingest    # read your sessions, the files are never changed
uv run aef ui        # http://127.0.0.1:8377
```

The first `ingest` downloads a small embedding model (about 90 MB) to `~/.cache/aef-models`. Set `AEF_EMBEDDER=lexical` to stay offline. Search then matches shared words, not meaning.

To look around without your own data: `make demo`. It uses made-up sessions in a database of its own, which goes away when you stop it.

## Connect Pi

For one run:

```bash
pi -e ./extensions/pi/aef.ts
```

For every run, and only if you decide to: `pi install ./extensions/pi`. The extension adds fitting notes before a task, reads the session after it, and connects the MCP server.

Any other MCP client can start the server with `uv run --project <this folder> aef mcp`.

## Commands

| Command | What it does |
|---|---|
| `aef ingest [--host pi] [--file F]` | Read sessions and file what recurs |
| `aef problems` | What fails, recurring first |
| `aef reflect pi:<session id>` | The full reflection on one session |
| `aef recall "<prompt>"` | The notes an agent would get for that prompt, or nothing |
| `aef search "<text>"` | Search memory |
| `aef proposals`, `aef show <id>` | Proposals, and one with its proof |
| `aef approve`, `reject`, `revoke <id>` | Decide. Asks for your passphrase |
| `aef config [name=value]` | Show or change settings. A change asks for your passphrase |
| `aef verify` | Check that nothing was altered |

## Good to know

- Approving an idea allows work on it. It installs nothing. Building and testing skills is Phase 2.
- AEF sees failures the host recorded. A failed command hidden by `; true` or `|| echo` counts as a success.
- Secrets are removed before anything is stored, by pattern. An unusual secret format can slip through, so treat `~/.aef` as private.
- An agent running as your own user can delete or break this data. It cannot forge your approval, and `aef verify` shows changes. [docs/governance.md](docs/governance.md) lists the limits.

## More

[Phase 1 results](docs/phase-1.md) · [Architecture](docs/architecture.md) · [Reflection](docs/reflection.md) · [Memory and schema](docs/memory.md) · [Governance and security](docs/governance.md) · [MCP tools](docs/mcp-tools.md) · [Adapters](docs/adapters.md) · [Developing](docs/developing.md)
