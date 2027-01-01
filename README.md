# Agent Evolution Framework (AEF)

AEF reads what your coding agent really did and finds the failures that keep coming back, each with the log lines that prove it. It proposes a fix only when the same failure shows up in two or more separate sessions, and only you can approve one.

It reads Pi and Claude Code sessions. Nothing is installed, changed or approved for you. Everything stays on this machine.

## Start

You need Docker and git, on macOS or Linux. Install AEF in one of these ways:

```bash
brew install phaezer/tap/agent-evolution-framework
pipx install agent-evolution-framework     # needs Python 3.12 or newer
pipx install .                             # from this folder, needs Python 3.12 or newer
```

Then:

```bash
aef up               # database on 127.0.0.1:5439
aef key              # choose your passphrase, do this before anything else
aef ingest           # read your sessions, the files are never changed
aef ui up            # opens http://localhost:8377
```

The database is in the Docker volume `aef_data`. Your key, the passwords and the history of decisions are in `~/.aef`. Back up both: one is no use without the other.

On the review page you can add Touch ID (Mac) or a security key (Mac and Linux), so you do not type the passphrase each time. Keep the passphrase: the terminal commands need it, and it is your backup.

Working over SSH? `aef tui` shows the same in the terminal: proposals with their proof, problems, what is in use, and your key. Approve there with your passphrase. From your own computer, `ssh -t HOST aef tui` opens it directly. Passkeys need the browser: run `aef ui up` on the host, connect with `ssh -L 8377:localhost:8377 HOST`, and open `http://localhost:8377` on your computer.

When your agent files a proposal, the review page starts if needed and opens in your browser at that proposal. Turn this off with `AEF_BROWSER=` (empty), or name another program there. Over SSH nothing opens, and the agent tells you the command for the terminal view instead. `aef down` stops the page.

The package named `aef` on PyPI is a different project.

The first `ingest` downloads a small embedding model (about 90 MB) to `~/.cache/aef-models`. Set `AEF_EMBEDDER=lexical` to stay offline. Search then matches shared words, not meaning.

To look around without your own data: `aef demo`. It uses made-up sessions in a database of its own, which goes away when you stop it.

## Connect Pi

For one run:

```bash
pi -e "$(aef extension)"
```

For every run, and only if you decide to: `pi install "$(aef extension)"`. The extension loads the skills and servers you approved, adds fitting notes before a task, reads the session after it, and connects the MCP server.

Any other MCP client can start the server with `aef mcp`.

## Commands

| Command | What it does |
|---|---|
| `aef up`, `aef down` | Start the database, or stop it and the review page. The data stays |
| `aef tui [id]` | The review page in the terminal, for example over SSH |
| `aef ui up`, `aef ui down` | Start the review page in the background and open it, or stop it |
| `aef ingest [--host pi] [--file F]` | Read sessions and file what recurs |
| `aef problems` | What fails, recurring first |
| `aef reflect pi:<session id>` | The full reflection on one session |
| `aef recall "<prompt>"` | The notes an agent would get for that prompt, or nothing |
| `aef search "<text>"` | Search memory |
| `aef proposals`, `aef show <id>` | Proposals, and one with its proof |
| `aef approve`, `reject`, `revoke <id>` | Decide. Asks for your passphrase |
| `aef skill list`, `show`, `compare` | Skills, their versions and test results |
| `aef skill create`, `modify`, `rollback`, `deprecate` | Draft a change to a skill. You still approve it |
| `aef skill test <id> --model M` | Try a draft with and without it, in containers. Costs model usage |
| `aef server find`, `check`, `list` | Look for MCP servers, judge a package, see those in use |
| `aef server test`, `rollback`, `remove <name>` | Try a server in a container, or propose a change |
| `aef server secret NAME` | Store a secret that an approved server may get |
| `aef report`, `aef effect <id>` | How sessions went, and whether an approved change helped |
| `aef benchmark list`, `propose` | The tests that versions of a skill are compared on. You sign them |
| `aef experiment skill <name> <files> --model M` | Compare new texts with today's, in containers. Costs model usage |
| `aef experiment settings <label:name=value>` | Replay past sessions under other settings. Free |
| `aef history show`, `propose` | The past sessions that methods are judged on. You sign them |
| `aef experiment method recall\|gaps <files>` | Try new ways for AEF itself to choose. Free |
| `aef methods` | How AEF makes its own choices now |
| `aef experiment list`, `show`, `compare`, `promote` | Read old experiments, or propose a winner |
| `aef config [name=value]` | Show or change settings. A change asks for your passphrase |
| `aef verify` | Check that nothing was altered |

## Good to know

- Approving an idea allows work on it and installs nothing. Approving a skill puts its text to use in Pi sessions that have the extension.
- An MCP server from outside needs your approval twice: to be downloaded and tried, and to be used. It runs in a container with only the permissions you signed. [docs/mcp-servers.md](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/mcp-servers.md) has the limits.
- AEF sees failures the host recorded. A failed command hidden by `; true` or `|| echo` counts as a success.
- Secrets are removed before anything is stored, by pattern. An unusual secret format can slip through, so treat `~/.aef` as private.
- An agent running as your own user can delete or break this data. It cannot forge your approval, and `aef verify` shows changes. [docs/governance.md](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/governance.md) lists the limits.

## More

[Skills](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/skills.md) · [MCP servers](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/mcp-servers.md) · [Phase 1 results](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/phase-1.md) · [Phase 2 results](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/phase-2.md) · [Phase 3 results](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/phase-3.md) · [Experiments](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/experiments.md) · [Phase 4 results](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/phase-4.md) · [Methods](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/methods.md) · [Phase 5 results](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/phase-5.md) · [Architecture](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/architecture.md) · [Reflection](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/reflection.md) · [Memory and schema](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/memory.md) · [Governance and security](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/governance.md) · [MCP tools](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/mcp-tools.md) · [Adapters](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/adapters.md) · [Developing](https://github.com/phaezer/agent-evolution-framework/blob/main/docs/developing.md)

## License

[MIT](https://github.com/phaezer/agent-evolution-framework/blob/main/LICENSE)
