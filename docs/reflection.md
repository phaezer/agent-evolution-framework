# Reflection

## What counts as evidence

A tool result the host marked as an error, a model call that failed, or a correction you typed. What an agent says about itself is not evidence. Each piece keeps the session file and line, and the page reads that file again to confirm it.

## From error to signature

`aef/core/reflection/signatures.py` gives each failure a name that is the same every time, such as `missing-command:pandoc`, `missing-path` or `usage:--icons`. An unknown message becomes `other:<program>:<message without paths, numbers and quotes>`.

Some nonzero exits are normal work: a search with no match, a failing test. They are counted as harmless and never proposed.

## The five classes

| Class | When |
|---|---|
| Temporary failure | One session, and it recovered or came from the environment |
| Isolated knowledge gap | One session, and it did not recover |
| Recurring procedural problem | Two or more sessions, something the agent does |
| Missing executable capability | Two or more sessions, a command or tool that is not there |
| Systemic limitation | Two or more sessions, something around the agent: login, network, limits |

One session is one task. Ten retries in one session are still one. A forked or resumed session copies old calls with their ids, so a copy is not counted again. `min_tasks` can be raised, never below 2.

## Numbers

- Confidence = sessions / (sessions + 1), times 0.7 for an unknown message. It says how sure AEF is that the problem recurs, not that the cause is right.
- Priority = sessions x reusability x confidence / (complexity + risk). The last three ratings are fixed per kind of problem, from 1 to 5.

## Limits

- Causes are labelled as hypotheses. The rules know the symptom, not the reason.
- Your corrections count as the same only when the wording matches closely.
- `evaluate_approach` compares counts from different tasks. It is not a controlled test, and under 5 calls it gives no verdict.

## Where the ideas come from

The abstracts of these papers were read, not the full texts. [Reflexion](https://arxiv.org/abs/2303.11366): keep verbal lessons between attempts. [Self-Refine](https://arxiv.org/abs/2303.17651): feedback and revision. [SAGE, a statistical acceptance gate](https://arxiv.org/abs/2609.36043): accepting any edit that raises an average lets regressions in, which matters for Phase 3. No paper named CASCADE was identified.
