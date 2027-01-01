# Experiments

An experiment compares one to four candidates with what you use today. Fixed rules judge the result, never a model.

## Skills

1. Someone proposes a **benchmark**: tasks for one skill, each with a command that checks the outcome.
2. You sign it. No version is compared on tests you have not signed.
3. Each candidate and today's version do every task, in containers without network.
4. A candidate that did better can be **promoted**: proposed exactly as it was tried. You still approve it.

```bash
aef benchmark propose word-files tests.json --reason "Judge every version alike"
aef experiment skill word-files marker.md short.md --model anthropic/claude-haiku-4-5 --repeats 5
aef experiment promote X-... marker --reason "It won on the benchmark"
```

## Settings

`min_tasks`, `recall_min_score` and `recall_limit` can be replayed over your past sessions, without a model. Each session sees only what was known before it. A note is useful when it named a failure that then happened.

```bash
aef experiment settings strict:recall_min_score=0.5 more:recall_limit=5
```

## Methods

Your agent can also try new ways for the framework itself to choose. See [methods](methods.md).

## How results are judged

- **Better** for a skill means it passed more runs than today. **Better** for settings means more useful notes without more wasted ones, or fewer wasted ones without losing a useful one.
- **"It could be luck"** is added to a skill result when chance alone would give such a lead more than 5% of the time (Fisher's exact test, stricter with more candidates). Settings results carry no such check.
- **Unfinished** runs count for nobody, and that candidate cannot win.
- Cost and time only break a tie between candidates that did better.

## The archive

Every experiment is kept, losers too: in a table that only accepts additions, and on its own git branch `experiment/X-...`. Its id is a hash of its content, so a later change shows. `main` holds approved work only.

## Did an approved change help?

`aef effect <id>` compares sessions before and after an approval, and says nothing until 5 sessions have passed. Those sessions had different tasks, so the answer is a sign and not proof. Only an experiment compares like with like.
