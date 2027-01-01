# Reflection

Reflection is how AEF turns session logs into named, counted failures. It uses fixed rules and no model, so the same logs always give the same result.

## What counts as evidence

A tool result the host marked as an error, a model call that failed, or a correction you typed. What an agent says about itself is not evidence. Each piece keeps the session file and line, and the page reads that file again to confirm it.

## From error to signature

Each failure gets a name that is the same every time, called its signature. Examples are `missing-command:pandoc`, `missing-path` and `usage:--icons`. The rules are in `aef/core/reflection/signatures.py`. An unknown message becomes `other:<program>:<message without paths, numbers and quotes>`.

Some nonzero exits are normal work: a search with no match, a failing test. They are counted as harmless and never proposed.

## The five classes

| Class | When |
|---|---|
| Temporary failure | One session, and it recovered or came from the environment |
| Isolated knowledge gap | One session, and it did not recover |
| Recurring procedural problem | Two or more sessions, something the agent does |
| Missing executable capability | Two or more sessions, a command or tool that is not there |
| Systemic limitation | Two or more sessions, something around the agent: login, network, limits |

AEF counts sessions, not errors. Ten retries in one session count once. A forked or resumed session holds copies of old calls, and AEF recognises those by their ids and does not count them again. The setting [`min_tasks`](configuration.md#settings) can raise the limit of two sessions, never lower it.

## Confidence and priority

- **Confidence** = sessions / (sessions + 1). With 3 sessions that is 75%. For an unknown message it is multiplied by 0.7. It says how sure AEF is that the problem recurs, not that the suggested cause is right.
- **Priority** = sessions × reusability × confidence / (complexity + risk). It sorts the waiting improvements. Reusability, complexity and risk are fixed ratings from 1 to 5 for each kind of problem.

## Limits

- Causes are labelled as hypotheses. The rules know the symptom, not the reason.
- Your corrections count as the same only when the wording matches closely.
- `evaluate_approach` compares counts from different tasks. It is not a controlled test, and under 5 calls it gives no verdict.

## Where the ideas come from

These papers shaped the design. Only their abstracts were read.

- [Reflexion](https://arxiv.org/abs/2303.11366): keep lessons in words between attempts.
- [Self-Refine](https://arxiv.org/abs/2303.17651): improve through feedback and revision.
- [SAGE](https://arxiv.org/abs/2609.36043): accepting every edit that raises an average lets new faults in. This is why AEF reports when a result could be luck.
