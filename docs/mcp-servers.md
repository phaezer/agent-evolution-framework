# MCP servers

An MCP server gives your agent new tools. The agent can find one or write one, but it takes your signature twice before a server from outside is used.

## The steps

```mermaid
flowchart LR
  F[Find and check] --> I{You: may it be<br>downloaded and tried?}
  F --> W[Or write one]
  I -->|yes| T[Build, scan, test<br>in a closed container]
  W --> T
  T --> R{You: may exactly this<br>image be used?}
  R -->|yes| U[Pi, Claude Code and OpenCode]
  U --> M[Calls counted]
```

1. **Find.** `discover_mcp` searches the public registry. `evaluate_mcp` checks the last release, license, repository, dependencies and known security holes (OSV). Nothing is downloaded.
2. **First signature.** Names one package, its exact version and its checksums. A server the agent writes itself skips this step, because you see all of its code.
3. **Test.** The server is built into a Docker image. Python packages install from wheels only and npm install scripts are off, so no package code runs while the build has network. Every package is checked for known holes, the server's own code is searched for risky parts, and its tools are called. The agent may correct wrong test calls without asking, but only for a server with no network, folders or secrets. The second approval then shows both versions. With any permission, other test calls need a new first signature.
4. **Second signature.** Covers the image, every tool description, the permissions and the hosts. Any change needs a new signature.
5. **Use.** Hosts start `aef server run <name>`, never the server itself.

## What a running server can do

Nothing but what you signed. By default: no network, no folders, no secrets, a read-only system, no extra rights, 1 GB of memory.

| Permission | Means |
|---|---|
| `network` | The internet, and also your local network and programs on this machine. It cannot be limited to one site |
| `folders` | Named folders, to read or to change. Never your home folder, `~/.aef`, `~/.ssh` or other places with keys |
| `secrets` | Names only. You store the value with `aef server secret NAME` |

Between the host and the server, AEF lets through only the signed tools. It drops the server's own instructions and refuses its attempts to question you or the model. Your signature is checked again on every call, so revoking works at once.

## Stop, remove, go back

- **Revoke** the newest version on the page: the version before it returns, or none.
- **Remove**: `aef server remove <name> --reason "..."`, then approve.
- **Go back**: `aef server rollback <name> <version> --reason "..."`, then approve.
- Revoking the download permission also ends the use.

Images stay in Docker, so that going back works. List them with `docker images 'aef-mcp-*'`.

## Hosts

- **Pi**: the extension asks for the approved servers at every start and again at each message, so an approval, an update or a removal counts from your next message, without a restart. Nothing is stored in Pi.
- **Claude Code**: approving runs `claude mcp add` for your user, and revoking runs `claude mcp remove`. Only entries named `aef-...` that belong to this data folder are touched.
- **OpenCode**: approving adds a `local` entry under `mcp` in `~/.config/opencode/opencode.json` (or `$OPENCODE_CONFIG_DIR/opencode.json`), and revoking takes it out. OpenCode merges that file with `opencode.jsonc`, so AEF never edits `opencode.jsonc` and your comments stay. Only entries named `aef-...` that belong to this data folder are touched. OpenCode reads its settings at start, so an approval counts from its next session.

## Limits

- Only packages from PyPI and npm that run on this machine. Servers on someone else's machine show up in a search but cannot be installed.
- A server that needs a browser, a compiler or an install script does not work in the image.
- No known holes and no warnings do not prove that a server is safe. The checks find known problems and obvious signs.
- What a tool answers is not checked. A server with network can return text that tries to steer your agent.
- A server of its own is always tested without network, even when it asks for it. The page says so.
- A secret is stored readable in `~/.aef/mcp-secrets.json`. Another program running as you can read it.

## With pi-mcp-adapter

`pi-mcp-adapter` replaces Pi's built-in MCP support and keeps the tools of extensions behind its `mcp` tool. The Pi extension therefore names the framework's tools in the system prompt and says how to reach them, so the agent uses them with or without the adapter. It also leaves out the `exposure` setting when Pi's settings turn off `builtin:mcp`, because the adapter does not use it and would warn at every start.
