<img src="https://raw.githubusercontent.com/phaezer/agent-evolution-framework/main/docs/assets/logo.svg" alt="" width="96" height="96">

# Agent Evolution Framework (AEF)

[![CI](https://github.com/phaezer/agent-evolution-framework/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/phaezer/agent-evolution-framework/actions/workflows/ci.yml)
[![Docs](https://github.com/phaezer/agent-evolution-framework/actions/workflows/docs.yml/badge.svg?branch=main)](https://phaezer.github.io/agent-evolution-framework/)
[![PyPI version](https://img.shields.io/pypi/v/agent-evolution-framework)](https://pypi.org/project/agent-evolution-framework/)
[![Python version](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Fphaezer%2Fagent-evolution-framework%2Fmain%2Fpyproject.toml)](https://github.com/phaezer/agent-evolution-framework/blob/main/pyproject.toml)
[![License: MIT](https://img.shields.io/github/license/phaezer/agent-evolution-framework)](https://github.com/phaezer/agent-evolution-framework/blob/main/LICENSE)

AEF reads what your coding agent did and finds the failures that keep coming back, each with the log lines that prove it. It proposes a fix only when the same failure shows up in two or more separate sessions, and only you can approve a proposal.

It reads the sessions of Pi, Claude Code, OpenCode, and GitHub Copilot Chat in VS Code. No skill, tool or setting changes without your approval. Your session data is stored on this machine. [How it works](https://phaezer.github.io/agent-evolution-framework/#how-it-works) lists what uses the internet.

<img src="https://raw.githubusercontent.com/phaezer/agent-evolution-framework/main/docs/assets/review-page.png" alt="The review page with made-up data: failures by session, a problem only you can fix, and two ideas and a skill that wait for approval" width="800">

*The review page, with made-up data.*

### Inspiration

The following papers served as inspiration for AEF's core functionality and reflection system

- [Reflexion](https://arxiv.org/abs/2303.11366): keep lessons in words between attempts.
- [Self-Refine](https://arxiv.org/abs/2303.17651): improve through feedback and revision.
- [SAGE](https://arxiv.org/abs/2609.36043): accepting every edit that raises an average lets new faults in.

## Start

> [!NOTE]
> AEF Currently only supports MacOS and Linux.

Ensure Docker and git are installed, then run **one** of these commands to install AEF:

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

> [!NOTE]
> The package named `aef` on PyPI is a different project.

To test AEF with dummy data, run `aef demo` after `aef up`.

To connect Pi: `pi install "$(aef extension)"`.

For Claude Code, OpenCode, GitHub Copilot Chat and other clients, see [Get started](https://phaezer.github.io/agent-evolution-framework/getting-started/#connect-your-agent).

## Three ways to use AEF

You can review and decide in a browser, in a full-screen terminal view, or with single commands. All three show the same proposals and sign your decisions with the same key, so you can switch at any time.

| Way | Start it | Good for | Sign with |
|---|---|---|---|
| Review page (GUI) | `aef ui up`, stop with `aef ui down` | Reading proposals and their proof in a browser. The only one with passkeys, such as Touch ID | Passphrase or passkey |
| Terminal view (TUI) | `aef tui` | The same review by keyboard, without a browser, for example over SSH | Passphrase |
| Commands (CLI) | `aef <command>` | Quick checks, and everything besides reviewing | Passphrase |

In the terminal view, keys `1` to `8` switch sections. In an open proposal, `a` approves, `r` rejects and `v` revokes.

Some work has only commands, such as reading new sessions with `aef ingest`. To review with commands:

```bash
aef problems         # what keeps failing, and what only you can fix
aef proposals        # list the proposals
aef show <id>        # read one, with its proof
aef approve <id>     # or: aef reject <id>, asks for your passphrase
```

[Review and approve](https://phaezer.github.io/agent-evolution-framework/review/) explains what an approval does. [Commands](https://phaezer.github.io/agent-evolution-framework/commands/) lists every command.

## Good to know

- Back up the Docker volume `aef_data` and the folder `~/.aef` together. One is no use without the other.
- AEF sees failures the host recorded. A failed command hidden by `; true` or `|| echo` counts as a success.
- Secrets are removed before anything is stored, by pattern. An unusual secret format can slip through, so treat `~/.aef` as private.
- An agent running as your own user can delete or break this data. It cannot approve anything without your passphrase or passkey, and `aef verify` reports altered records. [Governance and security](https://phaezer.github.io/agent-evolution-framework/governance/) lists the limits.

## Documentation

Full documentation can be found at <https://phaezer.github.io/agent-evolution-framework/>:

- [Get started](https://phaezer.github.io/agent-evolution-framework/getting-started/): install, connect your agent, back up, update, remove
- [Review and approve](https://phaezer.github.io/agent-evolution-framework/review/): the page, the terminal view, Touch ID, SSH
- [Skills](https://phaezer.github.io/agent-evolution-framework/skills/), [MCP servers](https://phaezer.github.io/agent-evolution-framework/mcp-servers/) and [Experiments](https://phaezer.github.io/agent-evolution-framework/experiments/)
- [Commands](https://phaezer.github.io/agent-evolution-framework/commands/) and [Configuration](https://phaezer.github.io/agent-evolution-framework/configuration/)

## TODO

- [ ] Add support for Windows
- [ ] Add support for CodeCompanion
- [ ] Add support for Codex

## Support AEF

If AEF is useful to you, you can [buy me a coffee](https://buymeacoffee.com/phaezer). Click the link or scan the code:

<a href="https://buymeacoffee.com/phaezer"><img src="https://raw.githubusercontent.com/phaezer/agent-evolution-framework/main/docs/assets/bmc_qr.png" alt="QR code for buymeacoffee.com/phaezer" width="180"></a>

## License

[MIT](https://github.com/phaezer/agent-evolution-framework/blob/main/LICENSE)
