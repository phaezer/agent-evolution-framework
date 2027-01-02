# Developing

You need Docker and [mise](https://mise.jdx.dev), which installs Python and uv for you. In a clone of the repository:

```bash
mise trust       # once, allows mise.toml
mise run up      # once, the tests use its database server
mise run test    # each test makes and removes its own database
mise run check   # lint and types
mise run docs    # these pages, at http://127.0.0.1:8000
```

The main test files:

| File | Checks |
|---|---|
| `tests/test_properties.py` | The promises, on every case of a small model |
| `tests/test_security.py` | Attempts to approve, forge, edit and hide |
| `tests/test_service.py` | Memory, git, versions, undo, ten writers at once |
| `tests/test_reflection.py` | Signatures, classes, adapters, redaction |
| `tests/test_methods.py` | Signed history, judging, hostile methods in real containers, fallback |
| `tests/test_experiments.py` | Benchmarks, judging, replay, the archive, promotion |
| `tests/test_mcp.py` | Every tool, through a real stdio client |
| `tests/test_view.py` | Labels, next steps, `aef todo`, and what only the owner can fix |
| `tests/test_docs.py` | That these pages name every command, tool, setting and variable |

GitHub runs the tests, lint and type checks on every pull request and every push to `main`. See [Releasing](releasing.md).

If you use pi-lens, silence a finding only when the code is right as it is, and give the reason: `# pi-lens-ignore: RULE -- reason`, on the line or the one above.

`AEF_OFFLINE=1` skips the one test that needs the search model.

## Teach AEF a new failure

Add a rule in `aef/core/reflection/signatures.py`, its wording in `_ADVICE` in `aef/core/reflection/engine.py`, and a case in `test_signatures`. Keep log text out of the wording, because it can reach a prompt.

The `type` in `_ADVICE` decides what happens with the failure. With `environment` or `permissions`, only the owner can fix it: it is never proposed, and its `fix` text is shown as the suggestion under [Yours to fix](review.md#yours-to-fix).

To run AEF with other folders, ports or images, see [Configuration](configuration.md#environment-variables).
