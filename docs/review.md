# Review and approve

No proposal takes effect until you sign it. You can do that on the review page, in a terminal view, or with single commands. All three show the same proposals and make the same kind of signature.

| Way | Start it | Sign with |
|---|---|---|
| Review page | `aef ui up`, stop with `aef ui down` | Passphrase or [passkey](#passkeys) |
| Terminal view | `aef tui` | Passphrase |
| Commands | `aef proposals`, `aef show <id>`, `aef approve <id>` | Passphrase |

When your agent files a proposal, the review page opens at it by itself. For a skill draft, it opens when the test ends. Proposals that AEF files while reading sessions do not open the page. Opening the page decides nothing. To stop it from opening by itself, set [`AEF_BROWSER`](configuration.md#environment-variables) to an empty value.

## Before you approve

- **Read the exact text.** That is what you sign. For an update, the page also shows the lines that change.
- **Look at the proof.** Each log line says whether it still matches the session file.
- **See who wrote it.** "Fixed rules" means no model was involved. "The agent, in its own words" may be wrong.
- **Read the test, not only its result.** The agent writes its own tests, and a weak test passes easily.

## What an approval does

Each proposal has a label that says what it is. On the page, a filled label means that approving puts it to use. An outlined label means that nothing your agent uses changes yet. The terminal view shows outlined labels in brackets.

| Label | After you approve |
|---|---|
| Idea | Nothing is installed or changed, and nothing is fixed yet. See [After you approve an idea](#after-you-approve-an-idea) |
| Skill | The exact text is used from the next Pi session |
| MCP server to test | The package may be downloaded and tested. The agent cannot use it yet |
| MCP server to use | The agent gets its tools, with the permissions shown |
| Fact | Pi is told this fact when it fits a task. Other agents find it when they search |
| Memory merge or memory removal | The old memories are hidden, not deleted. For a merge, the new statement becomes approved knowledge |
| Settings | They take effect right away |
| Tests for a skill, or past sessions to judge on | [Experiments](experiments.md) and [methods](methods.md) may be judged on it |
| AEF's own method | It makes one of AEF's own choices from now on |

## After you approve an idea

An idea names a problem and a possible fix. AEF does not start the work by itself, and your agent is not told that you approved. Open the approved idea and follow **What to do now**. The steps depend on the fix:

| The fix | Who makes it |
|---|---|
| A way of working, or something to know | Your agent. Choose **Copy message** and paste it into your agent's chat. The agent files a skill or a fact as a new proposal, and the fix is in use when you approve that one |
| A missing program | You install it. Or your agent looks for a replacement, with the message shown |
| A missing tool | Your agent, with the message shown. It looks for a replacement or an MCP server |

In your agent, [`/aef todo`](getting-started.md#carry-out-what-you-approved) lists these ideas and sends the message for you.

Your agent needs AEF's [MCP tools](mcp-tools.md) for this. In the terminal view, `c` copies the message. `aef approve <id>` prints the same steps.

To see whether a fix worked, look at **Failures by session** on the page later. The problem should stop showing up.

## Yours to fix

Some failures no agent can fix: being logged out, no credit left, a model your account cannot use, a model service that fails, no network, or a program without access. AEF cannot fix them either. It keeps the record and suggests what you can do. They are not proposals, so there is nothing to approve, reject or revoke.

| Where | How they are shown |
|---|---|
| Review page | The section **Yours to fix** |
| Terminal view | The tab **Yours**, with the number that still happen |
| Commands | `aef problems`, below the other problems |

Each one shows how often it happened, when it happened last, a suggestion, and the latest logged errors. Like a proposal, it appears only when the same failure shows up in two or more separate sessions.

You do not mark one as fixed. AEF marks it **No longer seen** when one of these is true:

- Five later sessions of the same agent did not have the error. For a program such as `gh`, only sessions that used it count.
- The same agent had a session 30 or more days after the last error, and the error did not return.

If the error returns, the problem goes back to **Still happening**.

Until version 0.1.4 these were ideas you could approve. Those ideas are no longer listed. Your signed decisions about them stay on record.

## Undo

Choose **Revoke** on the page, or run `aef revoke <id>`. What was in use before comes back. Rejecting and revoking are final for that proposal. To use the idea after all, a new proposal is needed.

## Passkeys

A passkey lets you sign with Touch ID or a security key in place of the passphrase. On the page, go to **How you approve**, choose **Add Touch ID or a security key** and enter your passphrase.

- Your browser and device must support the passkey feature PRF. If they do not, the page says so and you keep using the passphrase.
- Passkeys work only on the page at `localhost`. The terminal always needs the passphrase, so keep it.
- If you lose the passphrase, a working passkey can set a new one: choose **Change passphrase**.

!!! warning "Use the sensor only right after you clicked a button on the page"
    Another program on your computer could show a fake page and ask for your fingerprint. If a prompt appears before you clicked, cancel it.

## Over SSH

The terminal view needs no browser:

```bash
ssh -t HOST aef tui
```

To use the page, and your passkey, on your own computer:

1. On the remote computer, run `aef ui up`.
2. On your own computer, run `ssh -L 8377:localhost:8377 HOST` and leave it open.
3. Open `http://localhost:8377` on your own computer.
