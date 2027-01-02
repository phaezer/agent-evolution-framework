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

| Kind of proposal | After you approve |
|---|---|
| Improvement | The idea may be worked on. Nothing is installed or changed |
| Skill | The exact text is used from the next Pi session |
| Try an MCP server | The package may be downloaded and tested. The agent cannot use it yet |
| Use an MCP server | The agent gets its tools, with the permissions shown |
| Knowledge | Pi is told this fact when it fits a task. Other agents find it when they search |
| Merge or remove memories | The old memories are hidden, not deleted. For a merge, the new statement becomes approved knowledge |
| Settings | They take effect right away |
| Benchmark or history | [Experiments](experiments.md) and [methods](methods.md) may be judged on it |
| Method | It makes one of AEF's own choices from now on |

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
