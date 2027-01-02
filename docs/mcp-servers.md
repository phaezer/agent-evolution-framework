# MCP servers

An MCP server gives your agent new tools. The agent can find one or write one, and you decide whether it is used:

- **A server from outside** needs two signatures: one to download and try it, one to use it.
- **A server the agent wrote** needs one, to use it. You see all of its code.

## From search to use

```mermaid
flowchart TD
  F[Find and check] --> I{You: may it be<br>downloaded and tried?}
  F --> W[Or write one]
  I -->|yes| T[Build, scan, test<br>in a closed container]
  W --> T
  T --> R{You: may exactly this<br>image be used?}
  R -->|yes| U[Pi, Claude Code, OpenCode and Copilot Chat]
  U --> M[Calls counted]
```

1. **Find.** The agent searches the public registry and checks a package: last release, license, repository, dependencies, and known security holes from the [OSV](https://osv.dev) database. Nothing is downloaded. You can do the same with `aef server find` and `aef server check`.
2. **First signature.** It allows one package, in one exact version with its checksums, to be downloaded and tried.
3. **Test.** The server is built into a Docker image and its tools are called.
    - No package code runs while the build has network. Packages are downloaded first. Code that has to run to install them, such as a compiler step or an npm install script, runs afterwards without network and not as root.
    - The second approval lists the packages that were built this way under **Built on this machine**. The compiler is not in the final image.
    - Every package is checked for known holes, and the server's own code is searched for risky parts.
    - The test never touches your files or secrets. A server that asks for folders gets empty ones, and secrets are placeholders.
    - If a test call was wrong, the agent may correct it without asking, but only for a server with no network, folders or secrets. The second approval then shows both versions. With any permission, changed calls need a new first signature.
4. **Second signature.** It covers the image, every tool description, the permissions and the hosts. Any change needs a new signature.
5. **Use.** Hosts start `aef server run <name>`, never the server itself.

## What a running server can do

Only what you signed. By default it has no network, no folders and no secrets. It always runs on a read-only system without extra rights and with at most 1 GB of memory, or 2 GB with a browser.

| Permission | Means |
| --- | --- |
| `network` | The internet, and also your local network and programs on this machine. It cannot be limited to one site |
| `folders` | Named folders, to read or to change. Never your home folder, `~/.aef`, `~/.ssh` or other places with keys |
| `secrets` | Names only. You store the value with `aef server secret NAME` |
| `browser` | Chromium in the container, for servers such as `@playwright/mcp` and `chrome-devtools-mcp`. To open websites, the server also needs `network` |

**What `browser` means for you.** Chromium's own sandbox cannot start inside the locked container, so it is off. A harmful web page that breaks out of Chromium still has to break out of the container, but until then it can use everything else you gave the server: its network, folders and secrets. Give a browser server no folders or secrets that it does not need. Chromium is part of the signed image and does not update by itself. To get a newer one, test the server again and approve the new version.

Between the host and the server, AEF lets through only the signed tools. It drops the server's own instructions and refuses its attempts to question you or the model. Your signature is checked again on every call, so revoking works at once.

## Stop, remove, go back

- **Revoke** the newest version on the page: the version before it returns, or none.
- **Remove**: `aef server remove <name> --reason "..."`, then approve.
- **Go back**: `aef server rollback <name> <version> --reason "..."`, then approve.
- Revoking the download permission also ends the use.

Images stay in Docker, so that going back works. List them with `docker images 'aef-mcp-*'`.

## Hosts

- **Pi**: the extension asks for the approved servers at every start and again at each message, so an approval, an update or a removal takes effect from your next message, without a restart. Nothing is stored in Pi.
- **Claude Code**: approving runs `claude mcp add` for your user, and revoking runs `claude mcp remove`. An approval takes effect from its next session. Only entries named `aef-...` that belong to this data folder are touched.
- **OpenCode**: approving adds a `local` entry under `mcp` in `~/.config/opencode/opencode.json` (or `$OPENCODE_CONFIG_DIR/opencode.json`), and revoking takes it out. OpenCode merges that file with `opencode.jsonc`, so AEF never edits `opencode.jsonc` and your comments stay. Only entries named `aef-...` that belong to this data folder are touched. OpenCode reads its settings at start, so an approval takes effect from its next session.
- **GitHub Copilot Chat in VS Code**: approving adds a `stdio` entry under `mcpServers` in `$COPILOT_HOME/mcp-config.json` (or `~/.copilot/mcp-config.json`), and revoking removes it. Only entries named `aef-...` that belong to this data folder are touched. Copilot CLI reads the same file, so it gets these servers too. An approval takes effect from the next session.

## Limits

- Only packages from PyPI and npm that run on this machine. Servers on someone else's machine show up in a search but cannot be installed.
- The only browser is Chromium, without a window. A server that has a headless option needs it in its start arguments, such as `--headless` for `chrome-devtools-mcp`. A server that accepts only its own downloaded browser does not work.
- A browser starts empty each time. It has none of your logins.
- Files that a server saves, such as Playwright's page snapshots and screenshots, stay in the container, unless the server saves them in a folder that you let it change. Your agent cannot open a link to such a file. With `@playwright/mcp`, `browser_snapshot` returns the page's content in the answer itself.
- Install scripts that download something fail, because they get no network. AEF then installs the npm packages without running any install script, and the approval page shows a warning. The server may still work.
- A Python package without a ready-made file is built from its source on PyPI, at most 8 per server. This fails if the package needs a system library that the `python:3.12` image lacks, or a build tool that has no ready-made file.
- While packages are built, Docker's own limits apply, not the memory limit that a running server gets. A build may take up to 15 minutes.
- A check without findings does not prove that a server is safe. The checks find only known security holes and obvious warning signs.
- What a tool answers is not checked. A server with network can return text that tries to steer your agent.
- A server the agent wrote is always tested without network, even when it asks for it. The page says so.
- A secret is stored readable in `~/.aef/mcp-secrets.json`. Another program running as you can read it.

## With pi-mcp-adapter

AEF works with and without `pi-mcp-adapter`, and you have nothing to set up. The adapter replaces Pi's built-in MCP support and keeps tools behind its own `mcp` tool. The AEF extension tells the agent how to reach them in both cases.
