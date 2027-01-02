# Skills

A skill is a `SKILL.md` that tells the agent how to do one kind of task. The agent may draft and test one. The skill is used only after you sign its exact text. Approved skills work in Pi with the AEF extension. Claude Code, OpenCode and GitHub Copilot Chat do not load them yet.

## From failure to skill

1. The same failure shows up in two or more sessions.
2. The agent searches the skills that exist, then drafts a new one or a new version, with 1 to 5 tests. The draft gets its own git branch.
3. `aef skill test <id> --model provider/model` runs each test with the draft and with what is in use today, 3 times each. Change that with `--repeats`, from 1 to 5.
4. You read the text, the changed lines and the result on the page, then approve or reject.
5. The next Pi session loads it.
6. The page counts how often the failure behind the skill showed up before and after. That is a count, not proof that the skill caused the change.

Going back to an older version and retiring a skill are proposals too. Revoking an approval brings back the version before it. All commands are in [Commands](commands.md#skills).

## Tests

A test has exactly four fields: a `name`, a `prompt`, starting `files` (`{}` for none), and a `check`: a shell command that exits 0 only when the work is right.

```json
[{"name": "invoice", "prompt": "Turn invoice.html into something I can send as a PDF",
  "files": {"invoice.html": "<h1>Invoice 7</h1>"}, "check": "test -f invoice.print.html"}]
```

You need [Pi](adapters.md#supported-hosts) installed and logged in to the model you name. Every run gets a new container with no network, no files of yours, no credentials, no root user, and limits on memory and processes. Pi itself runs outside it, because it needs your model login, but its read, write, edit and bash tools all act inside the container. If a run could not finish, the result is "unfinished", never a pass or a fail.

Tests use your model and cost money. As an example, four runs with Claude Haiku 4.5 cost $0.15. If a test needs other programs, name a Docker image that has them in [`AEF_TRIAL_IMAGE`](configuration.md#environment-variables). AEF uses the same image for methods and Python MCP servers, so it must also have Python 3.12 and `bash`.

## What is refused

- Fields other than `name` and `description` at the top of the file, since others can widen what a skill may do
- Characters a reader cannot see, text that looks like a secret, and more than 20,000 characters
- A draft written for a version that is no longer in use
- Loading an approved skill if a file in its folder was changed or added, or is a link

## Limits

- The agent writes its own tests. Read the check before you trust the result.
- An agent with a shell could store a false test result. Results inform your decision, they are not signed.
- Few runs say little. 2 of 2 against 0 of 2 is a hint, not a measurement. To compare versions properly, use an [experiment](experiments.md).
- Skills hold text only, no scripts.
