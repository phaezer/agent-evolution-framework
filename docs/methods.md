# Methods

A method is a small piece of Python that makes one of AEF's own choices. Your agent can write better ones, and you decide whether they are used. Most people let the agent do this: ask it to "find a better recall method".

Two choices can be replaced:

| Name | What it chooses | Where it is used |
|---|---|---|
| `recall` | Which known failures to warn about at the start of a task | The notes Pi gets |
| `gaps` | Which recurring problems to put first | `identify_capability_gap`, `prioritize_improvements` |

Without an approved method, AEF uses its built-in way.

## From idea to use

1. You or the agent propose a **history**: all your recorded sessions older than a day, at least 10. You sign it. No method is judged before that, and each one is judged on the same sessions.
2. Each candidate answers the same question for every past session, as if it had just started. What then really happened is the judge.
3. A winner can be promoted: proposed exactly as it was tried. You see its code and numbers, and approve or reject it.

```bash
aef history propose --reason "Judge methods on what really happened"
# approve it on the review page, then:
aef experiment method recall near.py other.py
aef experiment promote X-... near --reason "Fewer notes that do not fit"
aef methods
```

It uses no model, so it is free. Docker must be running.

## Writing one

A method is a file with one function, `choose`. It gets a question and returns the signatures it picks, best first. This one keeps problems that fit the prompt well:

```python
def choose(case):
    near = [p for p in case["problems"] if p["similarity"] > 0.4]
    return [p["signature"] for p in sorted(near, key=lambda p: -p["similarity"])]
```

| Part of the question | Holds |
|---|---|
| `case` | `now`, `host`, `limit`, `min_score`, `prompt`, `problems`, `past`. For `gaps`, `prompt` and `past` are empty and `limit` is 3 |
| Each of `case["problems"]` | `signature`, `title`, `lesson`, `sessions`, `times`, `recovered`, `last_seen`, `commands`. For `recall` also `similarity` |
| Each of `case["past"]` | `started_at`, `host`, `similarity`, `failures` |

Only the Python standard library is available.

## How a method is judged

- **Better** means more useful picks without more wasted ones, or fewer wasted ones without losing a useful one. It must be better in the newer half of the sessions and no worse in the older half.
- For `recall`, a pick is useful when that failure happened in that session. For `gaps`, when it came back within 10 sessions.
- The page shows how many candidates were tried on the same history. The more there are, the likelier one wins by luck.

## What a method cannot do

- **Reach anything.** It runs in a container without network, secrets or your files.
- **Write notes.** It returns names of failures already on record. Anything else is dropped, and the wording stays fixed. Knowledge you approved is always shown first.
- **See the answer.** Questions are sent one at a time, without what happened next.
- **Get around you.** Signing, permissions, the audit trail and the judging rules cannot be replaced by a method.
- **Block your work.** After 2.5 seconds, or when Docker is off, the built-in way steps in. The **Results** section of the review page then shows why.
