# Methods

A method is a small piece of code that makes one choice for the framework itself. Your agent can write better ones, and you decide whether they are used.

| Slot | What it chooses | Where it is used |
|---|---|---|
| `recall` | Which known failures to warn about at the start of a task | The notes Pi gets |
| `gaps` | Which recurring problems to put first | `identify_capability_gap`, `prioritize_improvements` |

Without an approved method, the built-in way is used.

## From idea to use

1. Someone proposes a **history**: all your sessions older than a day. You sign it. No method is judged before that, and each one is judged on the same sessions.
2. Each candidate answers the same question for every past session, as if it had just started. What then really happened is the judge.
3. A winner can be promoted: proposed exactly as it was tried. You see its code and numbers, and approve or reject it.

```bash
aef history propose --reason "Judge methods on what really happened"
aef experiment method recall near.py other.py
aef experiment promote X-... near --reason "Fewer notes that do not fit"
aef methods
```

It uses no model, so it is free. Docker must be running.

## Writing one

```python
def choose(case):
    near = [p for p in case["problems"] if p["similarity"] > 0.4]
    return [p["signature"] for p in sorted(near, key=lambda p: -p["similarity"])]
```

- `case` has `now`, `host`, `limit`, `min_score`, `prompt`, `problems` and `past`. For `gaps`, `prompt` and `past` are empty.
- Each problem has `signature`, `title`, `lesson`, `sessions`, `times`, `recovered`, `last_seen`, `commands`, and for `recall` `similarity`.
- Each past session has `started_at`, `host`, `similarity` and `failures`.
- Only the Python standard library is there.

## How a method is judged

- **Better** means more useful picks without more wasted ones, or fewer wasted ones without losing a useful one. It must be better in the newer half of the sessions and no worse in the older half.
- For `recall`, a pick is useful when that failure happened in that session. For `gaps`, when it came back within 10 sessions.
- The page shows how many candidates were tried on the same history. The more there are, the likelier one wins by luck.

## What a method cannot do

- **Reach anything.** It runs in a container without network, secrets or your files.
- **Write notes.** It returns names of failures already on record. Anything else is dropped, and the wording stays fixed. Knowledge you approved is always shown first.
- **See the answer.** Questions are sent one at a time, without what happened next.
- **Get around you.** Signing, permissions, the audit trail and the judging rules cannot be replaced by a method.
- **Block your work.** After 2.5 seconds, or when Docker is off, the built-in way steps in. Results then shows why.
