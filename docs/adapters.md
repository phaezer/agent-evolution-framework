# Adapters

An adapter turns a host's log into a `Session`. The rest of AEF never sees the host's format. The contract is `RuntimeAdapter` in `aef/adapters/base.py`:

| Method | Returns |
|---|---|
| `discover()` | Every session file |
| `parse(path)` | A `Session`, or `None` |
| `skills()` | Installed skills |
| `run_task(...)` | The result of one task, done in a container |
| `registered_servers(home)`, `add_server(...)`, `remove_server(name)` | The approved servers in the host's own settings |

To add a host: write the class, add it to `aef/adapters/registry.py`, and test it with a small file in the host's format. Three rules:

- Use the host's own call id as `call_id`. That is how copies in forked sessions are recognised.
- Use the `stopped` kind when a person stopped or refused something. It is not a failure.
- Skip lines you cannot read. A live file often ends in half a line.

| Host | Reads | Status |
|---|---|---|
| Pi | `~/.pi/agent/sessions`, JSONL version 3 | Used on real sessions, plus the extension |
| Claude Code | `~/.claude/projects` | Used on real sessions. Approved servers are added to its settings |
| Codex, CodeCompanion | | Not built: no logs on this machine to test against |

Another host can also use the MCP server directly: `{"command": "aef", "args": ["mcp"]}`
