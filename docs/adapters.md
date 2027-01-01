# Adapters

An adapter teaches AEF to read one host's session files. It turns them into a `Session`, so the rest of AEF never sees the host's format.

## Supported hosts

| Host | Reads | Status |
|---|---|---|
| Pi | `~/.pi/agent/sessions`, JSONL version 3 | Used on real sessions. Has an extension |
| Claude Code | `~/.claude/projects` | Used on real sessions. Approved servers are added to its settings |
| OpenCode | `~/.local/share/opencode`: `opencode*.db`, and `storage/` from older versions | Used on real sessions in `storage/`. The database is tested against a copy of the tables in OpenCode 2.1.3. Approved servers are added to `opencode.json` |

Codex and CodeCompanion are not supported. Any MCP client can still [use AEF's tools](getting-started.md#another-mcp-client).

To read another folder, set the variables in [Configuration](configuration.md#environment-variables).

## OpenCode

Recent OpenCode versions (2.1.3 on this machine) keep sessions in a SQLite database, `opencode.db` (or `opencode-<channel>.db` for a beta). Older versions wrote one JSON file per session, message and part under `storage/`. The adapter reads both, and `$XDG_DATA_HOME/opencode` when that is set.

- **Paths.** A session in the database has the path `<folder>/opencode.db#<session id>`. An older session is its own file, `storage/session/<project>/<session id>.json`. A session is "gone" when the file before `#` is gone.
- **Read only.** The database is opened with `mode=ro`, so a running OpenCode is never locked or changed.
- **Subagents.** A session with a parent is filed under the session that started it, the same way Claude Code subagents are. Each is still read from its own path.
- **Events.** Text a person typed is `user`; text OpenCode added (`synthetic`) is left out. A finished or failed tool part is `tool`, with its `callID` and time. A part still running is skipped. A tool refused by a person or a permission rule, and a message stopped with `MessageAbortedError`, are `stopped`. Any other message error is `model_error`.
- **Usage.** Cost is OpenCode's own figure. Input counts cache writes, output counts reasoning, and cached counts cache reads.
- **Skills.** Read from `~/.config/opencode/skills`, `~/.claude/skills` and `~/.agents/skills`, the folders OpenCode loads.
- **Servers.** Written only to `opencode.json` in the config folder (`$OPENCODE_CONFIG_DIR`, else `~/.config/opencode`), as `{"type": "local", "command": [...], "environment": {"AEF_HOME": ...}, "enabled": true}`. OpenCode merges this file with `config.json` and `opencode.jsonc`, so AEF never has to edit a file with comments. The file is replaced in one rename.
- **Skill tests.** `aef skill test` runs on Pi only. OpenCode has no way yet to send its tool calls into the test container.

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
