# Governance and security

## Who may do what

| Level | Actions | How |
|---|---|---|
| 0 | Reflect, analyse, search, propose, store unreviewed notes | Automatic |
| 1 | Sandboxed experiments | Automatic, in containers without network. See [skills](skills.md) |
| 2 | Knowledge, merging and pruning memories, skills | Your passphrase or passkey |
| 3 | Settings, MCP servers, permissions, network | Your passphrase or passkey |

A proposal is `proposed`, `approved`, `rejected` or `revoked`. The only moves are approve, reject, and revoke after approve. Approving an improvement allows work on it and installs nothing.

`plan.md` section 9 lists `approve_improvement` and `reject_improvement` as MCP tools. They are left out on purpose: a tool an agent can call is not human approval.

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
| The agent uses its database login | It may not add decisions or change stored records |
| The agent uses the administrator login | A forged or edited decision fails its signature |
| A revocation is deleted from one copy | The other copy still counts |
| A page in your browser posts a decision | Refused: other origin, and no passphrase or passkey |
| Log text holds instructions | It never enters a prompt by itself. Search results call it untrusted |
| A skill file is changed after approval | It is not loaded, and `aef verify` names it |
| A server changes its tools after approval | The changed tools are held back. See [MCP servers](mcp-servers.md) |
| A package is swapped after approval | Its checksum differs, so the build stops. In use, only the signed image starts |
| A host still lists a revoked server | It does not start, and a running one refuses the next call |
| Secrets in logs | Removed by pattern before storage |

## Limits

- Anything running as your user can delete `~/.aef`, and can read `admin.env`. Deleting is visible, not prevented.
- Changing both copies of the chain together, by cutting decisions off the end, is not detected by the chain. The audit log shows a gap unless it is rebuilt too.
- Until you make your key, another program could make one first. Do it right after `aef up`. The page shows the key's fingerprint.
- A program that changes AEF's own code, or records your typing, can learn the passphrase. Full protection needs a separate user account.
- An agent with a shell can store a false test result for a skill or a server. It still cannot approve either. Images can be tested again with `aef server test`.
- An agent can write a false session file and read it in. The page compares proof with the session file, which shows that the file says so, not that it is true.

## Undo

Revoke the decision. Earlier knowledge, settings or memories come back. Git keeps the whole history in `~/.aef/repository`.

## Passkeys

A passkey is Touch ID, a security key, or another authenticator your browser supports. It opens the same signing key as the passphrase, so earlier approvals stay valid.

- **Adding one needs the passphrase**, or a passkey you already added. An agent has neither.
- **How it opens the key.** The browser's PRF extension returns a secret that only that passkey can make, and only after a fingerprint, a PIN or a touch. The key is stored a second time, encrypted with that secret. Nothing in the file opens it alone.
- **Where it works.** On the review page at `localhost`, in browsers and devices with PRF. Elsewhere, and in the terminal, use the passphrase.
- **Lost passphrase.** With a working passkey, choose Change passphrase on the page.

What it does not protect against:

- A program running as you can show a fake page on `localhost` and ask for your fingerprint. Use the sensor only right after you clicked a button on the review page yourself. To make this harder, `aef ui` holds both local addresses and does not start when one is taken.
- The page also opens by itself when the agent files a proposal. Opening it decides nothing: you still click and sign. A fingerprint prompt that appears before you clicked is not from this page, so cancel it.
- Removing a passkey or changing the passphrase does not change the signing key. An old copy of `owner.key.json` still opens with what opened it then.

## The terminal view

`aef tui` signs through the same code as the page and the commands, and only with the passphrase. It shows the same words, from `aef/view.py`. Recorded text is untrusted, so control characters and invisible characters appear as their number, such as `<U+001B>`, and cannot steer your terminal. As on a fake page, a program running as you could imitate this view: type your passphrase only in one you started yourself.
