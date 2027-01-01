# Developing

```bash
mise trust       # once, allows mise.toml
mise run up      # once, the tests use its database server
mise run test    # each test makes and removes its own database
mise run check   # lint and types
```

| File | Checks |
|---|---|
| `tests/test_properties.py` | The promises, on every case of a small model |
| `tests/test_security.py` | Attempts to approve, forge, edit and hide |
| `tests/test_service.py` | Memory, git, versions, undo, ten writers at once |
| `tests/test_reflection.py` | Signatures, classes, adapters, redaction |
| `tests/test_methods.py` | Signed history, judging, hostile methods in real containers, fallback |
| `tests/test_experiments.py` | Benchmarks, judging, replay, the archive, promotion |
| `tests/test_mcp.py` | Every tool, through a real stdio client |

GitHub runs the same checks on every push. See [releasing](releasing.md).

`AEF_OFFLINE=1` skips the one test that needs the embedding model.

To teach AEF a new failure, add a rule in `signatures.py`, its wording in `_ADVICE` in `engine.py`, and a case in `test_signatures`. Keep log text out of the wording, because it can reach a prompt.

| Variable | Meaning |
|---|---|
| `AEF_HOME` | Data folder, default `~/.aef` |
| `AEF_PORT` | Database port at first `aef up`, default 5439 |
| `AEF_EMBEDDER=lexical` | No model, match shared words |
| `AEF_LOG=INFO` | One JSON line per operation on stderr |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Send traces there. Nothing is sent without it |
