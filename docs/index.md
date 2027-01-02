![](assets/logo.svg){ width="96" height="96" }

# Agent Evolution Framework

AEF helps your coding agent stop repeating its mistakes. It reads the session files your agent already writes, finds failures that come back, and suggests a fix with the log lines that prove the problem. You decide which fixes are used.

[Get started](getting-started.md){ .md-button .md-button--primary }

## How it works

1. **Your agent works as usual.** Pi, Claude Code, OpenCode and GitHub Copilot Chat in VS Code keep a log of every session.
2. **AEF reads the logs.** A failure seen in one session is only reported. The same failure in two or more sessions counts as *recurring*.
3. **A proposal is filed.** It names the problem, the proof and a possible fix. A failure only you can fix, such as being logged out, gets [a suggestion for you](review.md#yours-to-fix) and no proposal. Your agent can also draft a skill or find a tool that solves it.
4. **You approve or reject.** Your passphrase or passkey signs the exact text you read. Without your signature, no proposed skill, tool, fact or setting is used.
5. **The agent gets what you approved**: a skill, a tool or a fact. You can revoke an approval at any time.

One thing needs no approval: in Pi, AEF warns the agent about recurring failures at the start of a task that fits. These warnings are fixed sentences that ship with AEF, filled in with at most the name of a program, tool or option. They are marked "not reviewed".

AEF stores your data on your computer. Only these things use the internet:

- The first `aef ingest` downloads a small search model.
- Docker downloads images, and packages for MCP servers you allow.
- Searching for and checking MCP servers asks public registries.
- Skill tests and skill experiments use the model provider you name.
- What AEF tells your agent goes to your agent's model provider, like everything else the agent reads.
- An MCP server has network access only if you signed for it.
- Traces are sent only if you set [`OTEL_EXPORTER_OTLP_ENDPOINT`](configuration.md#environment-variables).

## Words used here

| Word | Meaning |
|---|---|
| Host | The program your agent runs in: Pi, Claude Code, OpenCode or VS Code with GitHub Copilot Chat |
| Session | One conversation with the agent, as the host recorded it. For Claude Code and OpenCode, work by subagents belongs to the session that started them. AEF counts one session as one task |
| Signature (of a failure) | A fixed name for a kind of failure, such as `missing-command:pandoc` |
| Evidence | One recorded failure, with its file and line. Its id starts with `E-` |
| Proposal | A change that waits for your decision. Its id starts with `P-` |
| Idea | A proposal that names a problem and a possible fix. Approving it installs nothing: [the fix still has to be made](review.md#after-you-approve-an-idea). Commands and tools also call it an improvement |
| Skill | A text that tells the agent how to do one kind of task |
| MCP server | A program that gives the agent new tools |
| Experiment | A comparison of new versions with the one in use. Its id starts with `X-` |

## Where to go next

| You want to | Read |
|---|---|
| Install AEF and see first results | [Get started](getting-started.md) |
| Approve, reject or undo something | [Review and approve](review.md) |
| Have your agent carry out what you approved | [`/aef todo`](getting-started.md#carry-out-what-you-approved) |
| Teach the agent a better way to work | [Skills](skills.md) |
| Give the agent new tools | [MCP servers](mcp-servers.md) |
| Find out whether a new version is better | [Experiments](experiments.md) |
| Know what AEF protects you from, and what not | [Governance and security](governance.md) |
| Look up a command or a setting | [Commands](commands.md), [Configuration](configuration.md) |

## Support AEF

If AEF is useful to you, you can [buy me a coffee](https://buymeacoffee.com/phaezer). Click the link or scan the code:

[![QR code for buymeacoffee.com/phaezer](assets/bmc_qr.png){ width="180" }](https://buymeacoffee.com/phaezer)
