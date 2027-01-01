# Adapters

An adapter teaches AEF to read one host's session files. It turns them into a `Session`, so the rest of AEF never sees the host's format.

## Supported hosts

| Host | Reads | Status |
|---|---|---|
| Pi | `~/.pi/agent/sessions`, JSONL version 3 | Used on real sessions. Has an extension |
| Claude Code | `~/.claude/projects` | Used on real sessions. Approved servers are added to its settings |

Codex and CodeCompanion are not supported. Any MCP client can still [use AEF's tools](getting-started.md#another-mcp-client).

## Add a host

Write a class with these methods, add it to `aef/adapters/registry.py`, and test it with a small file in the host's format. The interface is `RuntimeAdapter` in `aef/adapters/base.py`.

| Method | Returns |
|---|---|
| `discover()` | Every session file |
| `parse(path)` | A `Session`, or `None` |
| `skills()` | Installed skills |
| `run_task(...)` | The result of one task, done in a container |
| `registered_servers(home)`, `add_server(...)`, `remove_server(name)` | The approved servers in the host's own settings |

Three rules:

- Use the host's own call id as `call_id`. That is how copies in forked sessions are recognised.
- Use the `stopped` kind when a person stopped or refused something. It is not a failure.
- Skip lines you cannot read. A live file often ends in half a line.
