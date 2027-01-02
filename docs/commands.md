# Commands

`aef <command> --help` lists every option. `<id>` is the id of a proposal, such as `P-191030df`, unless the table says otherwise.

## Start and stop

| Command | What it does |
|---|---|
| `aef up` | Start the database and apply updates to its tables |
| `aef down` | Stop the review page and the database container. The data stays. With your own database server, use `aef ui down` |
| `aef init` | Set up on a PostgreSQL server of your own. See [Configuration](configuration.md#your-own-database-server) |
| `aef key` | Make your owner key |
| `aef ui up`, `aef ui down` | Start the review page in the background and open it, or stop it |
| `aef ui serve` | Run the review page in this terminal |
| `aef tui [id]` | Review in the terminal. With an id, it opens that proposal first |
| `aef demo` | Try AEF on made-up sessions |
| `aef --version` | Show the version |

## Sessions and memory

| Command | What it does |
|---|---|
| `aef ingest` | Read new sessions and file proposals for what recurs. `--host pi --file F` reads one file. Hosts: `pi`, `claude-code`, `opencode`, `github-copilot-chat` |
| `aef problems` | What fails, recurring first. Below that, [what only you can fix](review.md#yours-to-fix), with a suggestion |
| `aef reflect <host>:<session id>` | Everything AEF found in one session that was read, such as `pi:01a2...` |
| `aef recall "<prompt>"` | The notes Pi would get for that prompt. Prints nothing when none fit, or when the prompt is shorter than 12 characters |
| `aef search "<text>"` | Search memory |
| `aef report` | How sessions went, whether approved changes helped, and finished experiments |
| `aef effect <id>` | Sessions before and after one approved change |

## Decide

| Command | What it does |
|---|---|
| `aef proposals` | List proposals |
| `aef show <id>` | One proposal with its proof |
| `aef todo [id]` | Approved ideas, servers and skill tests that wait for your agent. With an id, a summary and the message for the agent. In your agent, [`/aef todo`](getting-started.md#carry-out-what-you-approved) can send it |
| `aef approve <id>`, `aef reject <id>`, `aef revoke <id>` | Decide. Asks for your passphrase |
| `aef config` | Show the settings. `aef config name=value` changes one and asks for your passphrase |
| `aef verify` | Check that nothing was altered |

## Skills

See [Skills](skills.md). `create`, `modify`, `rollback` and `deprecate` only file a proposal. Nothing changes until you approve it.

| Command | What it does |
|---|---|
| `aef skill list` | Skills in use and drafts |
| `aef skill show <name>` | One skill with its tests, results and history |
| `aef skill compare <name> <first> <second>` | Compare two versions |
| `aef skill create <file> --tests <file> --reason "..."` | Draft a new skill |
| `aef skill modify <file> --reason "..."` | Draft a new version |
| `aef skill test <id> --model <provider/model>` | Run each of a draft's tests with the draft and with what is in use today, 3 times each. `--repeats` takes 1 to 5. Costs model usage |
| `aef skill rollback <name> <version> --reason "..."` | Propose going back |
| `aef skill deprecate <name> --reason "..."` | Propose to stop using it |

## MCP servers

See [MCP servers](mcp-servers.md). `rollback` and `remove` only file a proposal. There is no command that proposes a new server: your agent does that with its [tools](mcp-tools.md#mcp-servers).

| Command | What it does |
|---|---|
| `aef server list` | Servers in use, and how their calls went |
| `aef server find "<text>"` | Search the public registry |
| `aef server check <pypi or npm> <package>` | Upkeep, license and known security holes |
| `aef server test <name>` | Build and try a draft or an allowed package in a container |
| `aef server secret <NAME>` | Store a secret that an approved server may get |
| `aef server rollback <name> <version> --reason "..."` | Propose going back |
| `aef server remove <name> --reason "..."` | Propose to stop using it |
| `aef server sync` | Make Claude Code, OpenCode and GitHub Copilot Chat list exactly the approved servers |

## Experiments and methods

See [Experiments](experiments.md) and [Methods](methods.md). Here the ids of experiments start with `X-`.

| Command | What it does |
|---|---|
| `aef benchmark list` | The signed tests that skill versions are compared on |
| `aef benchmark propose <skill> <tests file> --reason "..."` | Propose such tests |
| `aef experiment skill <name> <files> --model <provider/model>` | Compare new texts with the one in use. Costs model usage |
| `aef experiment settings <label:name=value,...>...` | Replay past sessions under other settings. Free |
| `aef history show` | The signed past sessions that methods are judged on |
| `aef history propose --reason "..."` | Propose all sessions older than a day |
| `aef experiment method <recall or gaps> <files>` | Try new ways for AEF to choose. Free |
| `aef methods` | How AEF makes its own choices now |
| `aef experiment list`, `aef experiment show <X-id>` | Finished experiments, or one with every run |
| `aef experiment compare <X-id> <first> <second>` | The lines that differ between two candidates |
| `aef experiment promote <X-id> <candidate> --reason "..."` | Propose a winner |

## In your agent

| Command | What it does |
|---|---|
| `aef slash add <host>...` | Add [`/aef`](getting-started.md#type-aef-in-your-agent) to `claude-code`, `opencode` or `github-copilot-chat`, or refresh it. Pi has it from the extension |
| `aef slash remove <host>...` | Take it out again |

## For programs

Agents and the extension use these. You rarely need them.

| Command | What it does |
|---|---|
| `aef mcp` | The [MCP server](mcp-tools.md) |
| `aef extension` | Where the Pi extension is |
| `aef skill paths`, `aef server names --host pi` | What a host may load |
| `aef server run <name>` | Start an approved server |
