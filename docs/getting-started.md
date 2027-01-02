# Get started

This takes you from nothing to your first list of recurring failures.

## Before you start

You need macOS or Linux, git, and [Docker](https://docs.docker.com/get-docker/) running. Installing with pipx also needs Python 3.12 or newer.

## Install

=== "Homebrew"

    ```bash
    brew install phaezer/tap/agent-evolution-framework
    ```

=== "pipx"

    ```bash
    pipx install agent-evolution-framework
    ```

=== "From source"

    ```bash
    git clone https://github.com/phaezer/agent-evolution-framework
    cd agent-evolution-framework
    pipx install .
    ```

!!! warning "Not the package named `aef`"
    The package `aef` on PyPI is a different project. This one is `agent-evolution-framework`. Only its command is called `aef`.

## Try it on made-up data

This step is optional.

```bash
aef up
aef demo
```

Open the address it prints. The demo passphrase is printed too. The demo has a database of its own, which is removed when you press `Ctrl+C`.

## Use it on your own sessions

1. Start the database:

    ```bash
    aef up
    ```

2. Make your owner key, and choose a passphrase of 10 or more characters. Do this now: until you have a key, another program on your computer could make one first. A lost passphrase cannot be recovered without a [passkey](review.md#passkeys).

    ```bash
    aef key
    ```

3. Read your sessions. Your session files are never changed. The first time, this downloads a search model of about 90 MB.

    ```bash
    aef ingest
    ```

4. Open the review page:

    ```bash
    aef ui up
    ```

The page lists the failures that came back, those [only you can fix](review.md#yours-to-fix), and the proposals that wait for you. [Review and approve](review.md) explains what you see there. No recurring failures yet? Then there is nothing to decide. Run `aef ingest` again after more sessions.

## Connect your agent

### Pi

Install the extension for every run:

```bash
pi install "$(aef extension)"
```

To try it for one run only, use `pi -e "$(aef extension)"`.

The extension reads the current session each time the agent finishes its work, so you no longer need `aef ingest` for Pi. When a task starts, it adds warnings about recurring failures that fit the task. It also loads the skills and servers you approved and gives Pi the [MCP tools](mcp-tools.md).

### Claude Code

`aef ingest` reads its sessions. To let it use AEF's tools as well:

```bash
claude mcp add --scope user aef -- aef mcp
```

When you approve an MCP server for Claude Code, AEF adds it to Claude Code's settings. It is available from the next session. Approved skills and start-of-task warnings work in Pi only.

### OpenCode

`aef ingest` reads its sessions, from its database and from the `storage/` folder that older versions wrote. To let it use AEF's tools as well, add this to `~/.config/opencode/opencode.json`:

```json
{
  "mcp": {
    "aef": { "type": "local", "command": ["aef", "mcp"] }
  }
}
```

When you approve an MCP server for OpenCode, AEF adds it to that same file as `aef-<name>`. It is available from the next session. AEF never edits `opencode.jsonc`. Approved skills and start-of-task warnings work in Pi only.

### GitHub Copilot Chat in VS Code

`aef ingest` reads Copilot Chat sessions from VS Code's local session store. To give Copilot AEF's tools, add this to `$COPILOT_HOME/mcp-config.json` (default `~/.copilot/mcp-config.json`):

```json
{
  "mcpServers": {
    "aef": { "type": "stdio", "command": "aef", "args": ["mcp"], "tools": ["*"] }
  }
}
```

When you approve an MCP server for Copilot Chat, AEF adds it to that same file as `aef-<name>`. It is available from the next session. Copilot CLI reads this file too, so it gets the same servers. Approved skills and start-of-task warnings work in Pi only.

### Another MCP client

Start the server with the command `aef` and the argument `mcp`.

## Type `/aef` in your agent

`/aef ingest` in your agent runs `aef ingest`. Most other commands work the same way, and you can ask in plain words: `/aef what keeps failing?`

Two groups of commands work only in a terminal of your own: those that ask for your passphrase or a secret (`approve`, `reject`, `revoke`, `key`, `config name=value`, `server secret`), and those that keep running (`tui`, `demo`, `ui serve`, `mcp`, `server run`).

| Agent | Turn it on |
|---|---|
| Pi | Nothing to do. The extension brings it |
| Claude Code | `aef slash add claude-code` |
| OpenCode | `aef slash add opencode` |
| GitHub Copilot Chat | `aef slash add github-copilot-chat` |

Then start a new session in that agent. Several agents fit in one command: `aef slash add claude-code opencode`.

- **Pi** runs the command itself, without a model, and shows what it printed. Plain words go to the model.
- **The others** let the model run it. They may ask for your permission first, as for any command.
- **Approving stays with you.** `/aef approve` does not approve: AEF takes your passphrase only in a real terminal or on the review page. Never type it into a chat.
- **Your own files are safe.** If you already have an `aef` skill or command, AEF leaves it alone and says so.

### Carry out what you approved

Approving an idea changes nothing by itself. `/aef todo` lists what you approved and your agent can now do:

- **Ideas** whose fix an agent can make.
- **MCP servers** you allowed it to test.
- **Tests for a skill** that no version was compared on yet.

Choose one to see a summary and the exact message for the agent. AEF asks whether to send it to the agent you are in. Nothing is sent or changed without your yes. What the agent makes comes back as a new proposal for you to approve.

- **In Pi** you choose from a list with the arrow keys. If the agent is busy, it gets the message when it is done.
- **In the others** the agent shows the list and asks you in the chat.
- Approved skills and servers in use are not listed, because nothing is left to do. Problems only you can fix, such as being logged out, are never listed here. See [Yours to fix](review.md#yours-to-fix).
- An idea stays listed after a fix is filed, with a note, because AEF cannot know whether that fix covers it. Revoke the idea to take it off the list.

## Back up, update, remove

**Back up** both of these together. One is no use without the other.

- The Docker volume `aef_data`, which holds the database.
- The folder `~/.aef`, which holds your key, the passwords and the history of decisions.

**Update** with `brew upgrade agent-evolution-framework` or `pipx upgrade agent-evolution-framework`. Then run `aef up` to update the database, and `aef ui up` to restart the page. If you use `/aef`, run the same `aef slash add` again to refresh it.

!!! note "Homebrew, version 0.1.1 or older"

    These versions gave other programs a path that Homebrew deletes at the next upgrade. After updating, run `pi install "$(aef extension)"` once more, and remove the old entry from `pi list` with `pi remove <old path>`. If you approved MCP servers for Claude Code, OpenCode or Copilot, delete their `aef-<name>` entries there and run `aef server sync`, which writes them again.

**Remove:**

1. Revoke the MCP servers you approved, so that Claude Code, OpenCode and Copilot no longer list them.
2. If you connected an agent, take AEF out of it: `pi remove "$(aef extension)"`, `claude mcp remove --scope user aef`, or the `aef` entry in `opencode.json` or Copilot's `mcp-config.json`.
3. If you added `/aef`: `aef slash remove` with the same agents.
4. Run `aef down`.
5. Uninstall with `brew uninstall agent-evolution-framework` or `pipx uninstall agent-evolution-framework`.

Your data is still there after that. To delete it for good, remove the volume with `docker volume rm aef_data` and delete the folder `~/.aef`.
