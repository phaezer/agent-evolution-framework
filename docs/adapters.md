# Adapters

An adapter teaches AEF to read the host's session files. It turns them into a `Session`, so the rest of AEF never sees the host's format.

## Supported hosts

| Host                          | Reads                                                                                                     | Status                                                                                                                                                    |
| ----------------------------- | --------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Pi                            | `~/.pi/agent/sessions`, JSONL version 3                                                                   | Used on real sessions. Has an extension                                                                                                                   |
| Claude Code                   | `~/.claude/projects`                                                                                      | Used on real sessions. Approved servers are added to its settings                                                                                         |
| OpenCode                      | `~/.local/share/opencode`: `opencode*.db`, and `storage/` from older versions                             | Used on real sessions in `storage/`. The database is tested against a copy of the tables in OpenCode 2.1.3. Approved servers are added to `opencode.json` |
| GitHub Copilot Chat (VS Code) | VS Code `User/workspaceStorage` and global chat-session folders; JSONL mutation logs and older JSON files | Read-only. Tests use fixtures matching VS Code's storage format. Approved servers go in Copilot's user `mcp-config.json`                                  |

Codex and CodeCompanion are not currently supported. Any MCP client can still [use AEF's tools](getting-started.md#another-mcp-client).

To read another folder, set the variables in [Configuration](configuration.md#environment-variables).

A token count or cost that is missing or not a number counts as 0, so the totals can be too low. The rest of the session is still read.

## GitHub Copilot Chat in VS Code

VS Code stores workspace sessions under `workspaceStorage/<workspace id>/chatSessions`; it also stores empty-window and transferred sessions in global storage. Current versions use append-only `.jsonl` mutation logs; older versions use `.json`. AEF reconstructs the session from the log without changing either file. By default, AEF looks in the `User` folders of stable VS Code and VS Code Insiders. Set `AEF_COPILOT_CHAT_USER` to read another one instead.

User messages become `user` events. Completed serialized tool calls become `tool` events, including terminal output and exit status. A canceled response becomes `stopped`; failed responses become `model_error`. Prompt and completion tokens are counted, but Copilot does not provide a monetary cost here.

Personal skills are read from `$COPILOT_HOME/skills` (default `~/.copilot/skills`). AEF does not run Copilot's tools inside the skill-test container, so skill tests remain Pi-only.

Approved MCP servers are written to `$COPILOT_HOME/mcp-config.json` (default `~/.copilot/mcp-config.json`) using Copilot's `mcpServers` format. Only `aef-...` entries that belong to the current `AEF_HOME` are touched. Copilot CLI reads the same file.

Sources: [VS Code chat storage](https://github.com/microsoft/vscode/blob/c4648a5720ccc97447ee1d12966883571e9cb047/src/vs/workbench/contrib/chat/common/model/chatSessionStore.ts), [mutation-log format](https://github.com/microsoft/vscode/blob/c4648a5720ccc97447ee1d12966883571e9cb047/src/vs/workbench/contrib/chat/common/model/objectMutationLog.ts), [Copilot MCP configuration](https://code.visualstudio.com/docs/agents/reference/mcp-configuration), and [Copilot skill locations](https://code.visualstudio.com/docs/agents/reference/agent-skills-reference#_skill-locations).

## OpenCode

Recent OpenCode versions, such as 2.1.3, keep sessions in a SQLite database, `opencode.db` (or `opencode-<channel>.db` for a beta). Older versions wrote one JSON file per session, message and part under `storage/`. The adapter reads both from `~/.local/share/opencode`, or from `$XDG_DATA_HOME/opencode` when that variable is set.

- **Paths.** A session in the database has the path `<folder>/opencode.db#<session id>`. An older session is its own file, `storage/session/<project>/<session id>.json`. The review page reports the session file as gone when the file before `#` no longer exists.
- **Read only.** The database is opened with `mode=ro`, so a running OpenCode is never locked or changed.
- **Subagents.** A session with a parent is filed under the session that started it, the same way Claude Code subagents are. Each is still read from its own path.
- **Events.** Text a person typed is `user`; text OpenCode added (`synthetic`) is left out. A finished or failed tool part is `tool`, with its `callID` and time. A part still running is skipped. A tool refused by a person or a permission rule, and a message stopped with `MessageAbortedError`, are `stopped`. Any other message error is `model_error`.
- **Usage.** Cost is OpenCode's own figure. Input counts cache writes, output counts reasoning, and cached counts cache reads.
- **Skills.** Read from `skills` in the config folder (see **Servers**), `~/.claude/skills` and `~/.agents/skills`, the folders OpenCode loads.
- **Servers.** Written only to `opencode.json` in the config folder (`$OPENCODE_CONFIG_DIR`, else `$XDG_CONFIG_HOME/opencode`, else `~/.config/opencode`), as `{"type": "local", "command": [...], "environment": {"AEF_HOME": ...}, "enabled": true}`. OpenCode merges this file with `config.json` and `opencode.jsonc`, so AEF never has to edit a file with comments. The file is replaced in one rename.
- **Skill tests.** `aef skill test` runs on Pi only. OpenCode has no way yet to send its tool calls into the test container.

## Add a host

1. Write a class with the methods below. The interface is `RuntimeAdapter` in `aef/adapters/base.py`.
2. Add it to `ADAPTERS` in `aef/adapters/registry.py`.
3. If it can use approved MCP servers, add its name to `HOSTS` in `aef/core/mcp/rules.py` and to `Hosts` in `aef/mcp/self_evolution/server.py`.
4. Test it with a small file in the host's format.

| Method                                   | Returns                                                                                     |
| ---------------------------------------- | ------------------------------------------------------------------------------------------- |
| `discover()`                             | Every session file                                                                          |
| `parse(path)`                            | A `Session`, or `None`                                                                      |
| `skills()`                               | Installed skills                                                                            |
| `slash_file()`                           | Where the host looks for the text behind `/aef`, or `None`                                  |
| `run_task(...)`                          | The result of one task, done in a container. Raises `ValueError` if the host cannot do that |
| `registered_servers(home)`               | Names of the `aef-...` servers in the host's own settings that belong to this data folder   |
| `add_server(...)`, `remove_server(name)` | Nothing. They change the host's own settings                                                |

Three rules:

- Use the host's own call id as `call_id`. That is how copies in forked sessions are recognised.
- Use the `stopped` kind when a person stopped or refused something. It is not a failure.
- Skip lines you cannot read. A live file often ends in half a line.
