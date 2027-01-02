# Governance and security

Your agent may read, test and propose. Only you can approve. This page explains how that is enforced, and what it cannot stop. For the steps, see [Review and approve](review.md).

## Who may do what

| Level | Actions | How |
|---|---|---|
| 0 | Reflect, analyse, search, propose, store unreviewed notes | Automatic |
| 1 | Test drafts and run experiments | Automatic. Skills, servers and methods run in containers without network, except for an MCP server you allowed it for. Comparing settings runs no outside code and needs no container |
| 2 | Knowledge, merging and removing memories, skills, benchmarks, histories, improvements that need only a skill, a note or a closer look | Your signature |
| 3 | Settings, MCP servers and their permissions, methods, improvements that need a new program, access or a change outside the agent | Your signature |

Levels 2 and 3 both need your signature. Level 3 marks changes to what the agent or AEF itself can do, so read those with more care. Approving an improvement only allows work on the idea. An improvement the agent wrote in its own words is always level 3.

A proposal is `proposed`, `approved`, `rejected` or `revoked`. The only moves are approve, reject, and revoke after approve.

There are no MCP tools to approve or reject. They are left out on purpose: a tool an agent can call is not human approval.

## How a decision is made

1. `aef key` makes an Ed25519 key. The private half is stored encrypted with your passphrase (scrypt, ChaCha20-Poly1305).
2. You decide on the page or in a terminal. The signature covers the exact text you saw. If the proposal changed meanwhile, the decision is refused.
3. The decision joins a chain in which each entry holds the hash of the one before. The chain is kept in the database and in git.
4. Every read replays the chain. If anything does not add up, nothing is trusted and the page says so.

`aef verify` also checks the audit log, the git files, and that every commit on `main` belongs to a signed decision.

## Threats

| Threat | What happens |
|---|---|
| The agent approves through MCP | No such tool exists |
| The agent uses its database login | That login may not add decisions, and may not change or delete proposals, memories, test results or audit entries |
| The agent uses the administrator login | A forged or edited decision fails its signature |
| A revocation is deleted from one copy | The other copy still counts |
| A page in your browser posts a decision | Refused: other origin, and no passphrase or passkey |
| Log text holds instructions | AEF never adds log text to a prompt by itself. When the agent asks for log text, the tool tells it that the text is untrusted |
| A skill file is changed after approval | It is not loaded, and `aef verify` names it |
| A server changes its tools after approval | The changed tools are held back. See [MCP servers](mcp-servers.md) |
| A package is swapped after approval | Its checksum differs, so the build stops. In use, only the signed image starts |
| A host still lists a revoked server | It does not start, and a running one refuses the next call |
| Secrets in logs | Removed by pattern before storage |

## Limits

- Anything running as your user can delete `~/.aef`, and can read `admin.env`. Deleting is visible, not prevented.
- If someone removes the newest decisions from both the database and git, the chain itself cannot show it. The audit log then shows a gap, unless someone rebuilt it too.
- Until you make your key, another program could make one first. Make it right after `aef up`.
- A program that changes AEF's own code, or records your typing, can learn the passphrase. To protect against that, run the agent under a separate user account.
- An agent with a shell can store a false test result for a skill or a server. It still cannot approve either. Images can be tested again with `aef server test`.
- An agent can write a false session file and read it in. The page compares proof with the session file, which shows that the file says so, not that it is true.

## Passkeys

[Adding and using one](review.md#passkeys) is described with the review page. This is how it works:

- **It opens the same signing key** as the passphrase, so earlier approvals stay valid.
- **Adding one needs the passphrase**, or a passkey you already added. An agent has neither.
- **The browser's PRF extension** returns a secret that only that passkey can make, and only after a fingerprint, a PIN or a touch. The key is stored a second time, encrypted with that secret. Nothing in the file opens it alone.

It does not protect against these:

- A program that runs as you can show a fake page on `localhost` and ask for your fingerprint. To make this harder, `aef ui` takes both local addresses and does not start when one is in use.
- An old copy of `owner.key.json` still opens with the passphrase or passkey it had then. Removing a passkey or changing the passphrase does not change the signing key.

## The terminal view

`aef tui` signs through the same code as the page. Recorded text is untrusted, so control characters and invisible characters appear as their number, such as `<U+001B>`, and cannot steer your terminal. Another program could imitate this view, so type your passphrase only in one you started yourself.
