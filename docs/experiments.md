# Experiments

An experiment compares one to four new versions, called candidates, with what you use today. Fixed rules judge the result, never a model.

| Compare | Judged on | Cost |
|---|---|---|
| [Skill texts](#skills) | Tests you signed | Model usage |
| [Settings](#settings) | Your past sessions | Free |
| [Methods](methods.md), code that makes AEF's own choices | Past sessions you signed | Free |

## Skills

1. You or the agent propose a **benchmark**: tasks for one skill, each with a command that checks the outcome.
2. You sign it. No version is compared on tests you have not signed.
3. Each candidate and today's version do every task, in containers without network.
4. A candidate that did better can be **promoted**: proposed exactly as it was tried. You still approve it.

```bash
aef benchmark propose word-files tests.json --reason "Judge every version alike"
# approve it on the review page, then:
aef experiment skill word-files marker.md short.md --model anthropic/claude-haiku-4-5 --repeats 5
aef experiment promote X-... marker --reason "It won on the benchmark"
```

The tests file looks like the one for [skill tests](skills.md#tests). Each candidate is a file with the full skill text, and its file name becomes its label: `marker.md` is called `marker`. Labels use lowercase letters, numbers and single hyphens, and cannot be `today`.

## Settings

The three [settings](configuration.md#settings) can be replayed over your past sessions, without a model. You need at least 10 recorded sessions. Each session sees only what was known before it. A note is useful when it named a failure that then happened.

```bash
aef experiment settings strict:recall_min_score=0.5 more:recall_limit=5
```

This tries two candidates. The word before the colon is a label you choose.

## How results are judged

- **Better** for a skill means it passed more runs than today. **Better** for settings means more useful notes without more wasted ones, or fewer wasted ones without losing a useful one.
- **"It could be luck"** is added to a skill result when chance alone would give such a lead more than 5% of the time (Fisher's exact test, stricter with more candidates). Settings results carry no such check.
- **Unfinished** runs are not counted, and that candidate cannot win. If a run of today's version is unfinished, no candidate can win.
- If several skill candidates did better, the one with the most passes wins. Cost, then time, breaks a tie.

## The archive

Every experiment is kept, losers too: in a table that only accepts additions, and on its own git branch `experiment/X-...`. Its id is made from its content, so a later change shows. `main` holds approved work only.

## Did an approved change help?

`aef effect <id>` compares sessions before and after an approval, and answers "Too early to say" until there are 5 sessions after the approval. Those sessions had different tasks, so the answer is a sign and not proof. Only an experiment compares like with like.
